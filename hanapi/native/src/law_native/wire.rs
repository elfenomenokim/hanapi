use super::{string, Error, Guide, Params, Result};
use chrono::{Datelike, Duration as Days, NaiveDate, NaiveDateTime, Utc};
use chrono_tz::Asia::Seoul;
use encoding_rs::Encoding;
use regex::Regex;
use roxmltree::Document;
use serde_json::{json, Value};
use std::{borrow::Cow, fmt::Write, fs, io::Read, path::Path, sync::LazyLock, time::Duration};
use url::Url;

fn escape(s: &str) -> String {
    let mut output = String::new();
    for b in s.bytes() {
        if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'~') {
            output.push(char::from(b));
        } else if b == b' ' {
            output.push('+');
        } else {
            write!(output, "%{b:02X}").expect("string");
        }
    }
    output
}

pub(super) fn url(base: &str, params: &Params) -> String {
    let mut out = base.to_owned();
    let mut sep = if base.contains('?') { '&' } else { '?' };
    for (k, v) in params {
        out.push(sep);
        sep = '&';
        out.push_str(&escape(k));
        out.push('=');
        match v {
            Value::String(s) => out.push_str(&escape(s)),
            _ => out.push_str(&escape(&v.to_string())),
        }
    }
    out
}

pub(super) fn redact_url(input: &str, allow_sample: bool) -> String {
    static SENSITIVE: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"(?i)key|token|secret|password|^oc$|^authorization$").unwrap()
    });
    let Ok(parsed) = Url::parse(input) else {
        return input.to_owned();
    };
    let mut clean = parsed.clone();
    clean.set_query(None);
    clean.set_fragment(None);
    let _ = clean.set_username("");
    let _ = clean.set_password(None);
    let mut query = String::new();
    for (k, v) in parsed.query_pairs() {
        if !query.is_empty() {
            query.push('&');
        }
        let val = if SENSITIVE.is_match(&k) && !(allow_sample && k == "OC" && v == "test") {
            "[redacted]"
        } else {
            &v
        };
        write!(query, "{}={}", escape(&k), escape(val)).expect("string");
    }
    if !query.is_empty() {
        clean.set_query(Some(&query));
    }
    clean.set_fragment(parsed.fragment());
    clean.into()
}

pub(super) fn redact_value(value: &mut Value, secret: &str) {
    match value {
        Value::Object(m) => m.values_mut().for_each(|v| redact_value(v, secret)),
        Value::Array(a) => a.iter_mut().for_each(|v| redact_value(v, secret)),
        Value::String(s) => {
            if s.starts_with("https://") || s.starts_with("http://") {
                *s = redact_url(s, true);
            }
            if !matches!(secret, "test" | "sample") && secret.chars().count() > 3 {
                *s = s
                    .replace(secret, "[redacted]")
                    .replace(&escape(secret), "[redacted]");
            }
        }
        _ => {}
    }
}

pub fn file_setting(path: &Path, key: &str) -> std::io::Result<Option<String>> {
    let bytes = match fs::read_to_string(path) {
        Ok(s) => s,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(e),
    };
    Ok(bytes
        .lines()
        .rev()
        .filter_map(|line| {
            let line = line.trim();
            line.strip_prefix("export ").unwrap_or(line).split_once('=')
        })
        .find(|(name, _)| *name == key)
        .map(|(_, v)| v.trim().trim_matches(['\'', '"']).to_owned())
        .filter(|s| !s.is_empty()))
}

pub(super) fn credential(portable: bool) -> Result<String> {
    const NAME: &str = "LAW_GO_KR_OC";
    if let Ok(key) = std::env::var(NAME) {
        if !key.is_empty() {
            return Ok(key);
        }
    }
    if let Some(home) = std::env::home_dir() {
        let files: &[&str] = if portable {
            &[".config/hanapi/keys.env"]
        } else {
            &[
                ".secrets/all-keys.env",
                ".config/atlas-public-data/keys.env",
            ]
        };
        for file in files {
            if let Some(key) = file_setting(&home.join(file), NAME)
                .map_err(|_| Error::new("io_error", "파일을 읽거나 쓸 수 없습니다."))?
            {
                return Ok(key);
            }
        }
    }
    Ok("test".into())
}

pub(super) fn fetch(
    agent: &ureq::Agent,
    address: &Url,
    probe: bool,
    portable: bool,
) -> Result<Vec<u8>> {
    if address.scheme() != "https" || address.host_str() != Some("www.law.go.kr") {
        return Err(Error::new("http_error", "법령 API URL을 확인하세요."));
    }
    let attempts = if probe { 1 } else { 2 };
    for attempt in 0..attempts {
        let sent = agent
            .get(address.as_str())
            .header(
                "User-Agent",
                if portable {
                    "hanapi/1.0"
                } else {
                    "atlas-public-data/1.0"
                },
            )
            .config()
            .http_status_as_error(false)
            .timeout_global(Some(Duration::from_secs(if probe { 8 } else { 30 })))
            .build()
            .call();
        if let Ok(mut response) = sent {
            if response.status().is_success() {
                let mut data = Vec::new();
                if response
                    .body_mut()
                    .as_reader()
                    .read_to_end(&mut data)
                    .is_ok()
                {
                    return Ok(data);
                }
            } else {
                let status = response.status().as_u16();
                let mut bytes = Vec::new();
                let _ = response
                    .body_mut()
                    .as_reader()
                    .take(4096)
                    .read_to_end(&mut bytes);
                let detail = String::from_utf8_lossy(&bytes);
                let generic = |code, msg| Error::new(code, msg).with("http_status", status);
                if detail.contains("SERVICE_KEY_IS_NOT_REGISTERED") {
                    return Err(generic(
                        "not_applied",
                        "서비스키와 해당 데이터셋의 활용신청 상태를 확인하세요.",
                    )
                    .with("resultCode", "30"));
                }
                if detail.contains("SERVICE_KEY_IS_NOT_ACTIVATED") {
                    return Err(generic(
                        "key_pending",
                        "승인된 인증키가 아직 활성화되지 않았습니다.",
                    ));
                }
                if let Ok(doc) = Document::parse(&detail) {
                    let root = doc.root_element();
                    let element = |tag| root.descendants().skip(1).find(|n| n.has_tag_name(tag));
                    if let Some(code) = element("returnReasonCode")
                        .and_then(|n| n.text())
                        .filter(|s| !s.is_empty())
                    {
                        let msg = element("returnAuthMsg")
                            .and_then(|n| n.text())
                            .filter(|s| !s.is_empty())
                            .or_else(|| element("errMsg").and_then(|n| n.text()));
                        let kind = match code {
                            "12" => "not_found",
                            "20" | "21" | "30" | "31" | "32" => "auth_error",
                            _ => "http_error",
                        };
                        return Err(Error::new(
                            kind,
                            format!(
                                "제공기관 resultCode={code}, resultMsg={}",
                                msg.unwrap_or("None")
                            ),
                        )
                        .with("http_status", status)
                        .with("resultCode", code)
                        .with("provider_message", json!(msg)));
                    }
                }
                let kind = match status {
                    401 | 403 => "auth_error",
                    404 => "not_found",
                    _ => "http_error",
                };
                return Err(
                    Error::new(kind, format!("공식 API가 HTTP {status}로 응답했습니다."))
                        .with("http_status", status),
                );
            }
        }
        if attempt + 1 == attempts {
            break;
        }
    }
    Err(Error::new("http_error", "연결 오류로 조회하지 못했습니다."))
}

pub fn xml(bytes: &[u8]) -> Option<Cow<'_, str>> {
    if let Some((encoding, bom)) = Encoding::for_bom(bytes) {
        return encoding.decode_without_bom_handling_and_without_replacement(&bytes[bom..]);
    }
    if let Some(prolog) = bytes
        .strip_prefix(b"<?xml")
        .and_then(|bytes| bytes.split(|b| *b == b'?').next())
    {
        if let Some((_, value)) = std::str::from_utf8(prolog)
            .ok()
            .and_then(|s| s.split_once("encoding"))
        {
            let field = value.trim_start().strip_prefix('=')?.trim_start();
            let quote = field.chars().next().filter(|c| matches!(c, '\'' | '"'))?;
            let label = field[1..].split(quote).next()?;
            return Encoding::for_label(label.as_bytes())?
                .decode_without_bom_handling_and_without_replacement(bytes);
        }
    }
    std::str::from_utf8(bytes).ok().map(Cow::Borrowed)
}

pub(super) fn shift_sample(g: &Guide, items: &mut Params) {
    static DATE: LazyLock<Regex> =
        LazyLock::new(|| Regex::new(r"(?i)year|yymm|date|(?-i:Dt$|Dd$|Yy$)|_de$").unwrap());
    let today = Utc::now().with_timezone(&Seoul).date_naive();
    let anchor = NaiveDate::parse_from_str(
        &string(&g.verified["at"])
            .chars()
            .take(10)
            .collect::<String>(),
        "%Y-%m-%d",
    )
    .unwrap_or(today);
    for field in &g.params {
        let name = field.name.as_str();
        let lc = name.to_ascii_lowercase();
        if [
            "rgtstd",
            "issu_ymd",
            "applicationnumber",
            "applicationdate",
            "registrationdate",
            "registerdate",
            "publicationdate",
            "opendate",
            "start_dt",
        ]
        .iter()
        .any(|p| lc.contains(p))
            || matches!(name, "efYd" | "ancYd")
        {
            continue;
        }
        let hint = format!("{} {}", string(&field.format), field.desc_ko).to_lowercase();
        if !DATE.is_match(name)
            && ![
                "yyyy",
                "년월",
                "일자",
                "기준일",
                "조회연월",
                "사업연도",
                "연도",
                "년도",
            ]
            .iter()
            .any(|p| hint.contains(p))
        {
            continue;
        }
        let Some(value) = items.get_mut(name) else {
            continue;
        };
        let s = string(value);
        let digits = s.bytes().all(|b| b.is_ascii_digit());
        let format = match (s.len(), digits) {
            (8, true) => "%Y%m%d",
            (12, true) => "%Y%m%d%H%M",
            (14, true) => "%Y%m%d%H%M%S",
            (10, false) => "%Y-%m-%d",
            _ => "",
        };
        if s.len() == 6 && digits {
            let y = s[..4].parse::<i64>().expect("digits");
            let m = s[4..].parse::<i64>().expect("digits");
            let ix = y * 12 + m - 1
                + i64::from(today.year() - anchor.year()) * 12
                + i64::from(today.month())
                - i64::from(anchor.month());
            *value = format!("{:04}{:02}", ix.div_euclid(12), ix.rem_euclid(12) + 1).into();
        } else if s.len() == 4 && digits {
            let now = if name == "bsns_year" {
                today.year() - if today.month() >= 4 { 1 } else { 2 }
            } else {
                s.parse::<i32>().expect("digits") + today.year() - anchor.year()
            };
            *value = now.to_string().into();
        } else if !format.is_empty() {
            let dt = if format.contains("%H") {
                NaiveDateTime::parse_from_str(s, format).ok()
            } else {
                NaiveDate::parse_from_str(s, format)
                    .ok()
                    .and_then(|d| d.and_hms_opt(0, 0, 0))
            };
            if let Some(mut dt) = dt.and_then(|d| d.checked_add_signed(today - anchor)) {
                if name == "basDd" {
                    while dt.weekday().number_from_monday() > 5 {
                        dt -= Days::days(1);
                    }
                }
                *value = dt.format(format).to_string().into();
            }
        }
    }
}
