use super::{params, some, string, today, wire, Args, Client, Error, Registry, Result, BASE};
use chrono::NaiveDate;
use regex::Regex;
use serde_json::{json, Map, Value};
use std::{
    fs,
    io::{self, Write},
    path::Path,
    sync::LazyLock,
};
use url::Url;

const OPEN: &str = "https://open.law.go.kr/";
const SIGNUP: &str = "https://open.law.go.kr/LSO/openApi/cuAskList.do";
const KEY: &str = "LAW_GO_KR_OC";
const COMMANDS: &[&str] = &["search", "law", "history", "case"];
const COMMON: &[&str] = &["--help", "--all", "--fields", "--limit", "--json", "--md"];

fn usage(prog: &str, msg: &str) -> Error {
    let hint = msg.contains("unrecognized arguments").then_some(
        "값에 공백이 있으면 따옴표로 묶으세요: --name \"근로기준법 시행령\" · 인수 형식은 --help",
    );
    Error::new("usage_error", format!("명령 인수를 확인하세요: {msg}"))
        .action(format!("{prog} --help"))
        .with("parse_error", msg)
        .with("usage_hint", json!(hint))
}
fn prog(base: &str, command: &str) -> String {
    if command.is_empty() {
        base.into()
    } else {
        format!("{base} {command}")
    }
}
fn help(command: &str, base: &str) -> String {
    let page = match command {
        "search" => include_str!("help-search.txt"),
        "law" => include_str!("help-law.txt"),
        "history" => include_str!("help-history.txt"),
        "case" => include_str!("help-case.txt"),
        _ => include_str!("help.txt"),
    };
    page.replacen("law.py", base, 1)
}
fn article(value: &str, base: &str) -> Result<String> {
    static FULL: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"^(?:제)?([1-9]\d{0,3})(?:조)?(?:의([1-9]\d?)|-([1-9]\d?))?(?:제?[1-9]\d{0,3}항)?(?:제?[1-9]\d{0,3}호)?(?:[가-힣]목)?$").unwrap()
    });
    static PREFIX: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"^(?:제)?([1-9]\d{0,3})(?:조)?(?:의([1-9]\d?)|-([1-9]\d?))?").unwrap()
    });
    let value = value.split_whitespace().collect::<String>();
    let label = |m: regex::Captures<'_>| {
        m.get(2).or_else(|| m.get(3)).map_or_else(
            || m[1].to_owned(),
            |branch| format!("{}의{}", &m[1], branch.as_str()),
        )
    };
    if let Some(m) = FULL.captures(&value) {
        return Ok(label(m));
    }
    if let Some(m) = PREFIX.captures(&value) {
        if value[m.get(0).expect("captures").end()..].contains(['항', '호', '목']) {
            let label = label(m);
            return Err(Error::new("unsupported_subarticle","항·호·목 단독 선택은 지원하지 않습니다. 조 전체의 본문과 content에서 해당 항·호·목을 확인하세요.")
                .action(format!("같은 law 명령에서 --article {label} 사용")).with("supported_scope","whole_article").with("normalized_article",label));
        }
    }
    Err(Error::new(
        "invalid_params",
        "조문은 제18조의2, 18조의2, 18의2, 제18조의2 제3항 또는 18 형식으로 지정하세요.",
    )
    .action(format!("{base} law --help"))
    .with("supported_scope", "whole_article"))
}

enum Parse {
    Help(String),
    Args(Box<Args>),
}
fn parse(words: &[String], base: &str) -> Result<Parse> {
    let mut args = Args {
        display: 20,
        date: today(),
        ..Args::default()
    };
    let (mut i, mut rest, mut positional_closed) = (0, false, false);
    let (mut qs, mut unknown) = (Vec::new(), Vec::new());
    let mut has_target = false;
    while i < words.len() {
        let raw = &words[i];
        i += 1;
        let prog = prog(base, &args.command);
        let err = |msg: &str| usage(&prog, msg);
        if !rest && raw == "--" {
            rest = true;
            continue;
        }
        if !rest && raw.starts_with('-') && raw != "-" {
            let (name, inline) = raw
                .split_once('=')
                .map_or((raw.as_str(), None), |(n, v)| (n, Some(v)));
            let options: &[&str] = match args.command.as_str() {
                "search" => &[
                    "--target",
                    "--param",
                    "--operation",
                    "--query",
                    "--detail",
                    "--id",
                    "--display",
                ],
                "case" => &["--target", "--param", "--operation", "--id"],
                "law" => &["--name", "--id", "--date", "--article"],
                "history" => &["--name", "--id"],
                _ => &[],
            };
            let matches = COMMON
                .iter()
                .chain(options)
                .filter(|c| c.starts_with(name))
                .copied()
                .collect::<Vec<_>>();
            let opt = if name == "-h" {
                "--help"
            } else if matches.contains(&name) {
                name
            } else {
                match matches.as_slice() {
                    [n] => n,
                    [] => {
                        unknown.push(raw.as_str());
                        positional_closed |= !qs.is_empty();
                        continue;
                    }
                    _ => {
                        return Err(err(&format!(
                            "ambiguous option: {name} could match {}",
                            matches.join(", ")
                        )))
                    }
                }
            };
            positional_closed |= !qs.is_empty();
            if matches!(opt, "--all" | "--json" | "--md" | "--detail" | "--help") {
                if let Some(value) = inline {
                    return Err(err(&format!(
                        "argument {opt}: ignored explicit argument {value:?}"
                    )
                    .replace('"', "'")));
                }
                if opt == "--help" {
                    return Ok(Parse::Help(help(&args.command, base)));
                }
                if opt == "--detail" {
                    args.detail = true;
                }
                continue;
            }
            let value = if let Some(v) = inline {
                v
            } else {
                let missing = || err(&format!("argument {opt}: expected one argument"));
                let value = words.get(i).ok_or_else(missing)?;
                if value.starts_with('-') && value != "-" && value.parse::<i64>().is_err() {
                    return Err(missing());
                }
                i += 1;
                value
            };
            let int = || {
                value
                    .parse::<i64>()
                    .map_err(|_| err(&format!("argument {opt}: invalid int value: '{value}'")))
            };
            match opt {
                "--target" => {
                    args.target = value.into();
                    has_target = true;
                }
                "--param" => args.params.push(value.into()),
                "--operation" => args.operation = Some(value.into()),
                "--query" => args.query = Some(value.into()),
                "--fields" => args.fields = Some(value.into()),
                "--limit" => {
                    let n = int()?;
                    args.limit = Some(usize::try_from(n).unwrap_or(0));
                }
                "--display" => {
                    let n = int()?;
                    if !(1..=100).contains(&n) {
                        let choices = (1..=100)
                            .map(|n| n.to_string())
                            .collect::<Vec<_>>()
                            .join(", ");
                        return Err(err(&format!(
                            "argument --display: invalid choice: {n} (choose from {choices})"
                        )));
                    }
                    args.display = usize::try_from(n).expect("checked range");
                }
                "--date" => {
                    if value.len() != 8
                        || !value.bytes().all(|b| b.is_ascii_digit())
                        || NaiveDate::parse_from_str(value, "%Y%m%d")
                            .map_or(true, |d| chrono::Datelike::year(&d) < 1)
                    {
                        return Err(err("argument --date: date must be a valid YYYYMMDD"));
                    }
                    args.date = value.into();
                }
                "--name" => {
                    if args.id.is_some() {
                        return Err(err("argument --name: not allowed with argument --id"));
                    }
                    args.name = Some(value.into());
                }
                "--id" => {
                    if args.name.is_some() {
                        return Err(err("argument --id: not allowed with argument --name"));
                    }
                    args.id = Some(value.into());
                }
                "--article" => args.article = Some(article(value, base)?),
                _ => unreachable!(),
            }
        } else if args.command.is_empty() {
            if !COMMANDS.contains(&raw.as_str()) {
                return Err(err(&format!("argument command: invalid choice: '{raw}' (choose from 'search', 'law', 'history', 'case')")));
            }
            args.command.clone_from(raw);
            // argparse starts a separate child parse; '--' before the verb does not affect its flags.
            rest = false;
        } else if args.command == "search" && !positional_closed {
            qs.push(raw.as_str());
        } else {
            unknown.push(raw.as_str());
        }
    }
    if args.command.is_empty() {
        return Err(usage(base, "the following arguments are required: command"));
    }
    let p = prog(base, &args.command);
    if matches!(args.command.as_str(), "law" | "history")
        && args.name.is_none()
        && args.id.is_none()
    {
        return Err(usage(&p, "one of the arguments --name --id is required"));
    }
    if args.command == "case" && !has_target {
        return Err(usage(&p, "the following arguments are required: --target"));
    }
    if !unknown.is_empty() {
        return Err(usage(
            base,
            &format!("unrecognized arguments: {}", unknown.join(" ")),
        ));
    }
    if args.limit == Some(0) {
        return Err(usage(base, "--limit must be positive"));
    }
    if args.query.as_deref().and_then(some).is_none() && !qs.is_empty() {
        args.query = Some(qs.join(" ").trim().into());
    }
    args.all = words.iter().any(|w| w == "--all");
    Ok(Parse::Args(Box::new(args)))
}

fn registry(path: &Path) -> Result<Registry> {
    let file = match fs::read(path) {
        Ok(bytes) => bytes,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Registry::default()),
        Err(_) => return Err(Error::new("io_error", "파일을 읽거나 쓸 수 없습니다.")),
    };
    serde_json::from_slice(&file).map_err(|_| Error::value())
}

fn described(e: &Error, key: Option<&str>) -> Value {
    static PENDING: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(
            r"NOT[_ ](?:YET[_ ])?ACTIV(?:E|ATED)|KEY_PENDING|활성화 대기|승인 후 반영|승인 대기",
        )
        .unwrap()
    });
    static QUOTA: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(
            r"LIMITED_NUMBER_OF_SERVICE_REQUESTS|QUOTA_EXCEEDED|한도.{0,10}초과|호출.{0,10}초과",
        )
        .unwrap()
    });
    let combined = format!(
        "{} {}",
        e.message,
        string(e.details.get("provider_message").unwrap_or(&Value::Null))
    )
    .to_uppercase();
    let (mut code, mut advice) = (e.code, None);
    if e.details.get("http_status").and_then(Value::as_u64) == Some(429) {
        code = "quota_exceeded";
    } else if matches!(
        e.code,
        "http_error"
            | "api_error"
            | "auth_error"
            | "invalid_response"
            | "upstream_error"
            | "not_applied"
            | "not_registered"
    ) {
        code = if PENDING.is_match(&combined) {
            "key_pending"
        } else if matches!(e.code, "not_applied" | "not_registered") {
            "not_registered"
        } else if combined.contains("EXPIRED") || combined.contains("만료") {
            "key_expired"
        } else if QUOTA.is_match(&combined) {
            "quota_exceeded"
        } else {
            "upstream_error"
        };
    }
    match code {
        "not_registered"=>advice=Some("Check the key and apply for this dataset (활용신청) at the URL. If already approved, check activation before retrying."),
        "key_pending"=>advice=Some("Approval has not taken effect. Wait for activation and retry doctor --json."),
        "key_expired"=>advice=Some("Renew the key or dataset authorization at the URL, then repeat setup."),
        "quota_exceeded"=>advice=Some("Wait for the quota to reset or request a larger allowance at the URL."),
        "upstream_error"=>advice=Some(if e.code=="auth_error"{"Check credentials, service approval and any registered IP restrictions at the URL."}else{"Check provider status and access restrictions before retrying."}),
        _=>{},
    }
    let action = e.action.as_deref().unwrap_or(OPEN);
    let mut error = json!({"code":code,"message":e.message,"action":advice.unwrap_or(action)});
    if advice.is_some() {
        error["key"] = json!(key);
        error["url"] = json!(if key.is_some() { SIGNUP } else { action });
        error["keyless_alternative"] = json!(key.map(|_| {
            "Omit the OC for the limited OC=test sample; IP restrictions may still apply."
        }));
        if code != e.code {
            error["legacy_code"] = e.code.into();
        }
    }
    error
}

fn projection(value: &Value, fields: Option<&str>) -> Result<Value> {
    let Some(fields) = fields.and_then(some) else {
        return Ok(value.clone());
    };
    let mut tree = Map::new();
    for field in fields.split(',') {
        let mut node = &mut tree;
        for part in field.trim().split('.') {
            if part.is_empty() {
                return Err(Error::new(
                    "usage_error",
                    "--fields requires comma-separated field names",
                ));
            }
            node = node
                .entry(part)
                .or_insert_with(|| Value::Object(Map::new()))
                .as_object_mut()
                .expect("projection tree");
        }
    }
    fn select(value: &Value, want: &Map<String, Value>) -> Value {
        if want.is_empty() {
            return value.clone();
        }
        match value {
            Value::Array(v) => Value::Array(v.iter().map(|v| select(v, want)).collect()),
            Value::Object(v) => Value::Object(
                v.iter()
                    .filter_map(|(k, v)| {
                        if let Some(descend) = want.get(k).and_then(Value::as_object) {
                            Some((k.clone(), select(v, descend)))
                        } else if ["ok", "error", "source", "license", "attribution"]
                            .contains(&k.as_str())
                        {
                            Some((k.clone(), v.clone()))
                        } else {
                            None
                        }
                    })
                    .collect(),
            ),
            _ => value.clone(),
        }
    }
    Ok(select(value, &tree))
}

fn json_chars(v: &Value) -> usize {
    // json.dumps(..., ensure_ascii=False) counts Unicode characters, including its separators.
    match v {
        Value::Object(m) => {
            2 + m.len().saturating_sub(1) * 2
                + m.iter()
                    .map(|(k, v)| json_chars(&json!(k)) + 2 + json_chars(v))
                    .sum::<usize>()
        }
        Value::Array(a) => {
            2 + a.len().saturating_sub(1) * 2 + a.iter().map(json_chars).sum::<usize>()
        }
        _ => v.to_string().chars().count(),
    }
}
fn bounds(v: &mut Value, path: &str, changes: &mut Vec<Value>, limit: usize, all: bool) {
    match v {
        Value::Array(a) => {
            let mut size = 0;
            let total = a.len();
            let mut shown = 0;
            for (i, item) in a.iter_mut().take(limit).enumerate() {
                let start = changes.len();
                bounds(item, &format!("{path}[{i}]"), changes, limit, all);
                if !all {
                    size += json_chars(item);
                    if i > 0 && size > 24000 {
                        changes.truncate(start);
                        break;
                    }
                }
                shown += 1;
            }
            a.truncate(shown);
            if shown < total {
                changes
                    .push(json!({"path":path,"total":total,"shown":shown,"truncated":total-shown}));
            }
        }
        Value::Object(m) => {
            for (k, v) in m {
                let p = if path.is_empty() {
                    k.clone()
                } else {
                    format!("{path}.{k}")
                };
                bounds(v, &p, changes, limit, all);
            }
        }
        Value::String(s) if !all => {
            let len = s.chars().count();
            if len > 6000 {
                let end = s.char_indices().nth(6000).expect("length checked").0;
                s.truncate(end);
                s.push_str("… [--all for full text]");
                changes.push(json!({"path":path,"characters":len,"shown_characters":6000,"truncated_characters":len-6000}));
            }
        }
        _ => {}
    }
}

fn decision(v: &Value) -> String {
    let date = some(string(&v["date"])).unwrap_or_else(|| string(&v["effective_date"]));
    let cite = format!("[{}]({})", string(&v["title"]), string(&v["link"]));
    [cite.as_str(), string(&v["case_number"]), date]
        .into_iter()
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>()
        .join(" · ")
}
fn pretty(v: &Value) -> String {
    serde_json::to_string_pretty(v).expect("JSON value")
}
fn markdown(v: &Value) -> String {
    let mut lines = vec![format!("Credential: {}", string(&v["credential"]))];
    let s = |k: &str| string(&v[k]);
    if v["ok"] == false {
        return format!(
            "{}\n{}: {} · {}",
            lines[0],
            string(&v["error"]["code"]),
            string(&v["error"]["message"]),
            string(&v["error"]["action"])
        );
    }
    if let Some(rows) = v["articles"].as_array() {
        for row in rows {
            let (major, tail) = string(&row["article"])
                .split_once('의')
                .map_or((string(&row["article"]), String::new()), |(m, b)| {
                    (m, format!("의{b}"))
                });
            lines.push(format!(
                "[{} 제{major}조{tail}]({}) · 시행 {} · 기준 {}",
                s("title"),
                s("link"),
                s("effective_date"),
                s("as_of")
            ));
            lines.push(string(&row["text"]).into());
        }
    } else if let Some(rows) = v["results"].as_array() {
        let listed = v["targets"].as_array();
        if let Some(listed) = listed {
            lines.push(format!(
                "Targets: {}",
                listed.iter().map(string).collect::<Vec<_>>().join(", ")
            ));
            if let Some(errs) = v["target_errors"].as_array() {
                for row in errs {
                    lines.push(format!(
                        "Not searched: {} ({})",
                        string(&row["target"]),
                        string(&row["message"])
                    ));
                }
            }
        }
        for row in rows {
            let prefix = if listed.is_some() {
                format!("[{}] ", string(&row["target"]))
            } else {
                String::new()
            };
            lines.push(format!(
                "- {prefix}[{}]({}) · {} · ID {}",
                string(&row["title"]),
                string(&row["link"]),
                string(&row["date"]),
                string(&row["id"])
            ));
        }
        if rows.is_empty() {
            lines.push("No results.".into());
        }
        if !v["detail"].is_null() {
            lines.push(format!("Detail: {}", decision(&v["detail"])));
        }
        if let Some(row) = v["detail_error"].as_object() {
            lines.push(format!(
                "Detail not available: [{} {}]({}) ({})",
                string(&row["target"]),
                string(&row["id"]),
                string(&row["link"]),
                string(&row["message"])
            ));
        }
    } else if v.get("title").is_some() {
        lines.push(decision(v));
    } else {
        return pretty(v);
    }
    lines.join("\n\n")
}

pub fn main(words: &[String], spec: &Path, portable: bool) -> i32 {
    let base = if portable { "law.py" } else { "apd.py law" };
    let (mut source, mut key, mut cred, mut fields, mut limit) =
        (BASE.to_owned(), String::new(), "none", None, None);
    let mut command = words
        .iter()
        .find(|s| !s.starts_with('-'))
        .cloned()
        .unwrap_or_default();
    let probe = words == ["--probe"];
    let annex = matches!(words,[flag,_,_] if flag=="--annex");
    let payload = (|| -> Result<Value> {
        let (args, reg) = if probe || annex {
            command = if probe { "search" } else { "law" }.into();
            (None, Registry::default())
        } else {
            let mut args = match parse(words, base)? {
                Parse::Help(text) => return Ok(json!({"_help":text})),
                Parse::Args(args) => args,
            };
            command.clone_from(&args.command);
            fields.clone_from(&args.fields);
            limit = args.limit;
            if args.command == "search"
                && args.target.is_empty()
                && args.operation.as_deref().and_then(some).is_some()
            {
                return Err(Error::new(
                    "missing_params",
                    "--operation을 쓰려면 --target을 지정하세요.",
                )
                .with("missing_params", json!(["target"])));
            }
            let reg = registry(spec)?;
            if !args.target.is_empty() {
                if let Some(guide) = reg.targets().find(|g| g.title_ko == args.target) {
                    args.target.clone_from(&guide.target);
                }
                if super::fields(&args.target).is_none()
                    && !reg.endpoints.iter().any(|g| g.target == args.target)
                {
                    return Err(Error::new(
                        "not_found",
                        format!("등록되지 않은 법령 대상: {}", args.target),
                    )
                    .with(
                        "targets",
                        json!(reg
                            .targets()
                            .map(|g| json!({"id":g.target,"name_ko":g.title_ko}))
                            .collect::<Vec<_>>()),
                    ));
                }
            }
            (Some(args), reg)
        };
        key = wire::credential(portable)?;
        cred = if key == "test" {
            "test-sample"
        } else {
            "configured"
        };
        let agent = ureq::Agent::new_with_defaults();
        let mut law = Client::new(key.clone(), |url: &Url| {
            source = wire::redact_url(url.as_str(), false);
            wire::fetch(&agent, url, probe, portable)
        });
        if probe {
            return law.request(
                "lawSearch.do",
                "law",
                params(&[("query", "근로기준법"), ("display", "1")]),
                |_| Ok(json!({})),
            );
        }
        if annex {
            return law.annex(&words[1], &words[2]);
        }
        law.dispatch(&reg, args.as_deref().expect("parsed command"))
    })();
    if let Ok(v) = &payload {
        if let Some(help) = v.get("_help").and_then(Value::as_str) {
            return emit(help, 0);
        }
    }
    let envelope = |ok: bool| json!({"ok":ok,"module":"law","command":command,"credential":cred,"source":source,"license":null,"error":null});
    let output = payload.and_then(|result| {
        let mut body = envelope(true);
        body.as_object_mut()
            .expect("envelope")
            .extend(result.as_object().expect("law result").clone());
        projection(&body, fields.as_deref())
    });
    let (mut output, code) = match output {
        Ok(v) => (v, 0),
        Err(e) => {
            let mut body = envelope(false);
            body["error"] = described(&e, (!key.is_empty()).then_some(KEY));
            body.as_object_mut().expect("envelope").extend(e.details);
            (body, 1)
        }
    };
    wire::redact_value(&mut output, &key);
    let all = words.iter().any(|v| v == "--all") || annex;
    let mut changes = Vec::new();
    if !all || limit.is_some() {
        let n = limit.unwrap_or(20);
        bounds(&mut output, "", &mut changes, n, all);
        if !changes.is_empty() {
            let rows = changes
                .iter()
                .filter_map(|v| v["truncated"].as_u64())
                .sum::<u64>();
            let chars = changes
                .iter()
                .filter_map(|v| v["truncated_characters"].as_u64())
                .sum::<u64>();
            output["output_limits"] = json!({"max_rows_per_list":n,"all_flag":"--all","truncated":rows,"truncated_characters":chars,"details":changes});
        }
    }
    let mut text = if !probe
        && !annex
        && words.iter().any(|v| v == "--md")
        && !words.iter().any(|v| v == "--json")
        && fields.as_deref().and_then(some).is_none()
    {
        let mut text = markdown(&output);
        if let Some(limits) = output.get("output_limits") {
            text.push_str(&format!("\n\nOutput truncated: {} rows, {} characters; use --all for full retrieved output.",limits["truncated"],limits["truncated_characters"]));
        }
        text
    } else {
        pretty(&output)
    };
    text.push('\n');
    emit(&text, code)
}
fn emit(text: &str, code: i32) -> i32 {
    let mut out = io::stdout().lock();
    match out.write_all(text.as_bytes()).and_then(|()| out.flush()) {
        Ok(()) => code,
        Err(e) if e.kind() == io::ErrorKind::BrokenPipe => 141,
        Err(_) => 1,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn article_spelling_and_refusals() {
        for (a, b) in [
            ("제18조의2 제3항", "18의2"),
            ("18조의2제3항", "18의2"),
            ("17-3", "17의3"),
            ("18", "18"),
        ] {
            assert_eq!(article(a, "apd.py law").unwrap(), b);
        }
        assert_eq!(
            article("제3항", "apd.py law").unwrap_err().code,
            "unsupported_subarticle"
        );
        assert_eq!(
            article("제0조", "apd.py law").unwrap_err().code,
            "invalid_params"
        );
    }
}
