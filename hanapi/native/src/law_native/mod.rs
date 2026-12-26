//! The Korean official law API: one implementation for the CLI and the search hint.
mod cli;
mod wire;

use chrono::Local;
use indexmap::IndexMap;
use regex::Regex;
use roxmltree::{Document, Node};
use serde::Deserialize;
use serde_json::{json, Map, Value};
use std::{collections::HashSet, sync::LazyLock};
use url::Url;

pub use cli::main;
pub use wire::{file_setting, xml};
pub const BASE: &str = "https://www.law.go.kr/DRF/";
const DEFAULT_TARGETS: &[&str] = &["law", "prec", "expc", "nlrc", "moelCgmExpc"];
const LOOKUP: &str = "요청한 법령·조문 또는 API 응답을 확인하세요.";

type Params = IndexMap<String, Value>;
type Result<T> = std::result::Result<T, Error>;

#[derive(Debug)]
pub struct Error {
    code: &'static str,
    message: String,
    action: Option<String>,
    details: Map<String, Value>,
}

impl Error {
    pub(crate) fn new(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
            action: None,
            details: Map::new(),
        }
    }
    fn with(mut self, key: &str, value: impl Into<Value>) -> Self {
        self.details.insert(key.into(), value.into());
        self
    }
    fn action(mut self, value: impl Into<String>) -> Self {
        self.action = Some(value.into());
        self
    }
    fn lookup(status: &'static str) -> Self {
        let code = match status {
            "not_found" | "article_not_found" | "ambiguous_law" => "not_found",
            _ => "http_error",
        };
        Self::new(code, LOOKUP).with("status", status)
    }
    fn value() -> Self {
        Self::new("invalid_params", "인수 값을 확인하세요.")
    }
}

#[derive(Default)]
struct Args {
    command: String,
    target: String,
    name: Option<String>,
    id: Option<String>,
    date: String,
    article: Option<String>,
    query: Option<String>,
    display: usize,
    detail: bool,
    params: Vec<String>,
    operation: Option<String>,
    all: bool,
    fields: Option<String>,
    limit: Option<usize>,
}

#[derive(Deserialize)]
struct Field {
    name: String,
    #[serde(default)]
    required: bool,
    #[serde(default)]
    format: Value,
    #[serde(default)]
    desc_ko: String,
}

#[derive(Deserialize)]
struct Guide {
    id: String,
    target: String,
    title_ko: String,
    url: String,
    kind: String,
    #[serde(default)]
    sample: Params,
    #[serde(default)]
    fixed_query: Params,
    #[serde(default)]
    params: Vec<Field>,
    #[serde(default)]
    verified: Value,
}

#[derive(Default, Deserialize)]
struct Registry {
    endpoints: Vec<Guide>,
}

impl Registry {
    fn guide(&self, target: &str, kind: &str, id: Option<&str>) -> Option<&Guide> {
        self.endpoints
            .iter()
            .find(|g| g.target == target && g.kind == kind && id.is_none_or(|id| id == g.id))
    }
    fn targets(&self) -> impl Iterator<Item = &Guide> {
        let mut seen = HashSet::new();
        self.endpoints
            .iter()
            .filter(move |g| seen.insert(&g.target))
    }
}

fn fields(target: &str) -> Option<(&'static str, &'static str, &'static str)> {
    Some(match target {
        "law" | "eflaw" => ("법령ID", "법령명한글", "시행일자"),
        "prec" => ("판례일련번호", "사건명", "선고일자"),
        "expc" => ("법령해석례일련번호", "안건명", "회신일자"),
        "nlrc" => ("결정문일련번호", "제목", "등록일"),
        "ttSpecialDecc" => ("특별행정심판재결례일련번호", "사건명", "의결일자"),
        "moelCgmExpc" => ("법령해석일련번호", "안건명", "해석일자"),
        "eiac" | "decc" => (
            if target == "eiac" {
                "결정문일련번호"
            } else {
                "행정심판재결례일련번호"
            },
            "사건명",
            "의결일자",
        ),
        "iaciac" => ("결정문일련번호", "사건", "의결일자"),
        _ => return None,
    })
}

fn child<'a, 'i>(node: Node<'a, 'i>, key: &str) -> Option<Node<'a, 'i>> {
    node.children().find(|n| n.has_tag_name(key))
}
fn raw<'a>(node: Node<'a, '_>, key: &str) -> &'a str {
    child(node, key).and_then(|n| n.text()).unwrap_or("")
}
fn clean(text: &str) -> String {
    static BREAKS: LazyLock<Regex> =
        LazyLock::new(|| Regex::new(r"(?i)<br\s*/?>|</(?:p|div|li|tr)>").unwrap());
    static TAGS: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"(?i)</?(?:p|div|span|b|strong|i|em|a|table|tbody|tr|td|ul|ol|li)\b[^>]*>")
            .unwrap()
    });
    let lines = BREAKS.replace_all(text, "\n");
    let stripped = TAGS.replace_all(&lines, "");
    html_escape::decode_html_entities(&stripped)
        .trim()
        .to_owned()
}
fn text(node: Node<'_, '_>, key: &str) -> String {
    clean(raw(node, key))
}

fn data(node: Node<'_, '_>) -> Value {
    let mut map = Map::new();
    for el in node.children().filter(Node::is_element) {
        let name = el.tag_name();
        let key = name.namespace().map_or_else(
            || name.name().to_owned(),
            |ns| format!("{{{ns}}}{}", name.name()),
        );
        let value = if el.children().any(|n| n.is_element()) {
            data(el)
        } else {
            json!(clean(el.text().unwrap_or("")))
        };
        match map.entry(key) {
            serde_json::map::Entry::Vacant(entry) => {
                entry.insert(value);
            }
            serde_json::map::Entry::Occupied(mut entry) => match entry.get_mut() {
                Value::Array(items) => items.push(value),
                first => *first = json!([std::mem::take(first), value]),
            },
        }
    }
    Value::Object(map)
}

fn rows<'a, 'i>(
    root: Node<'a, 'i>,
    target: &str,
) -> impl Iterator<Item = Node<'a, 'i>> + use<'a, 'i> {
    let tag = match target {
        "eflaw" => "law",
        "ttSpecialDecc" => "decc",
        "moelCgmExpc" => "cgmExpc",
        _ => target,
    }
    .to_owned();
    root.children()
        .filter(move |n| n.has_tag_name(tag.as_str()))
}
fn string(v: &Value) -> &str {
    v.as_str().unwrap_or("")
}
fn some(s: &str) -> Option<&str> {
    (!s.is_empty()).then_some(s)
}
fn today() -> String {
    Local::now().format("%Y%m%d").to_string()
}
fn params(pairs: &[(&str, &str)]) -> Params {
    pairs
        .iter()
        .map(|(k, v)| ((*k).into(), (*v).into()))
        .collect()
}

fn link(target: &str, identifier: &str, effective: &str) -> String {
    if matches!(target, "law" | "eflaw") {
        let fields = params(&[("lsiSeq", identifier), ("efYd", effective)])
            .into_iter()
            .filter(|(_, v)| !string(v).is_empty())
            .collect();
        wire::url("https://www.law.go.kr/LSW/lsInfoP.do", &fields)
    } else {
        wire::url(
            &format!("{BASE}lawService.do"),
            &params(&[
                ("OC", "test"),
                ("target", target),
                ("ID", identifier),
                ("type", "HTML"),
            ]),
        )
    }
}
fn normalize(node: Node<'_, '_>, target: &str) -> Value {
    let (id, title, date) = fields(target).expect("normalized target");
    let (id, title, date, master) = (
        text(node, id),
        text(node, title),
        text(node, date),
        text(node, "법령일련번호"),
    );
    let mut result = json!({"id":id, "title":title, "date":date, "link":link(target, some(&master).unwrap_or(&id), &date)});
    if matches!(target, "law" | "eflaw") {
        result["master_id"] = master.into();
        result["promulgation_date"] = text(node, "공포일자").into();
        result["amendment"] = text(node, "제개정구분명").into();
        result["state"] = text(node, "현행연혁코드").into();
    }
    result
}

fn total(root: Node<'_, '_>) -> Result<i64> {
    some(&text(root, "totalCnt"))
        .unwrap_or("0")
        .parse()
        .map_err(|_| Error::value())
}

pub struct Client<F> {
    key: String,
    fetch: F,
}
impl<F> Client<F>
where
    F: FnMut(&Url) -> Result<Vec<u8>>,
{
    pub fn new(key: String, fetch: F) -> Self {
        Self { key, fetch }
    }

    fn request<T>(
        &mut self,
        endpoint: &str,
        target: &str,
        given: Params,
        extract: impl FnOnce(Node<'_, '_>) -> Result<T>,
    ) -> Result<T> {
        let mut query = params(&[("OC", &self.key), ("target", target), ("type", "XML")]);
        query.extend(given);
        let address = Url::parse(&wire::url(&format!("{BASE}{endpoint}"), &query))
            .map_err(|_| Error::value())?;
        let bytes = (self.fetch)(&address)?;
        let decoded = wire::xml(&bytes).ok_or_else(|| Error::lookup("invalid_response"))?;
        let doc = Document::parse(&decoded).map_err(|_| Error::lookup("invalid_response"))?;
        let root = doc.root_element();
        let tag = root.tag_name().name();
        if tag == "Response" && raw(root, "result").contains("검증에 실패") {
            return Err(Error::new("auth_error", "OC가 없거나 이 기기의 공인 IP가 등록되지 않았습니다. open.law.go.kr OPEN API 신청의 수정에서 IP를 추가하세요.").action("https://open.law.go.kr/"));
        }
        let code = raw(root, "resultCode");
        if !matches!(code, "" | "00") {
            return Err(Error::lookup("api_error").with("resultCode", code));
        }
        if tag.eq_ignore_ascii_case("error")
            || tag.eq_ignore_ascii_case("html")
            || root.descendants().skip(1).any(|n| n.has_tag_name("error"))
        {
            return Err(Error::lookup("api_error"));
        }
        if endpoint == "lawSearch.do" && child(root, "totalCnt").is_none() {
            return Err(Error::lookup("invalid_response"));
        }
        extract(root)
    }

    fn id(&mut self, name: Option<&str>, id: Option<&str>) -> Result<String> {
        if let Some(id) = id.and_then(some) {
            return Ok(id.to_owned());
        }
        let name = name.unwrap_or("");
        self.request(
            "lawSearch.do",
            "eflaw",
            params(&[("query", name), ("nw", "3"), ("display", "100")]),
            |root| {
                let exact = |joining: bool| {
                    let joined = |s: &str| s.split_whitespace().collect::<String>();
                    rows(root, "eflaw")
                        .filter(|n| {
                            [text(*n, "법령명한글"), text(*n, "법령약칭명")]
                                .iter()
                                .any(|s| {
                                    if joining {
                                        joined(s) == joined(name)
                                    } else {
                                        s == name
                                    }
                                })
                        })
                        .map(|n| text(n, "법령ID"))
                        .collect::<HashSet<_>>()
                };
                let mut ids = exact(false);
                if ids.is_empty() {
                    ids = exact(true);
                }
                if ids.len() == 1 {
                    return Ok(ids.into_iter().next().expect("one ID"));
                }
                let status = if ids.is_empty() {
                    "not_found"
                } else {
                    "ambiguous_law"
                };
                Err(Error::lookup(status).with(
                    "candidates",
                    Value::Array(rows(root, "eflaw").map(|n| normalize(n, "eflaw")).collect()),
                ))
            },
        )
    }

    fn versions<T>(
        &mut self,
        id: &str,
        cutoff: Option<&str>,
        mut consume: impl FnMut(Node<'_, '_>) -> T,
    ) -> Result<Vec<T>> {
        let mut query = params(&[
            ("page", "1"),
            ("LID", id),
            ("sort", "efdes"),
            ("display", if cutoff.is_some() { "1" } else { "100" }),
        ]);
        if let Some(date) = cutoff {
            query.insert("efYd".into(), format!("00010101~{date}").into());
        }
        let mut page: i64 = 1;
        let mut result = Vec::new();
        loop {
            let done = self.request("lawSearch.do", "eflaw", query.clone(), |root| {
                let records = rows(root, "eflaw");
                if cutoff.is_some() {
                    result.extend(records.take(1).map(&mut consume));
                    return Ok(true);
                }
                let start = result.len();
                result.extend(&mut records.map(&mut consume));
                Ok(page.saturating_mul(100) >= total(root)? || start == result.len())
            })?;
            if done {
                return Ok(result);
            }
            page += 1;
            query.insert("page".into(), page.into());
        }
    }

    pub fn statute(
        &mut self,
        name: Option<&str>,
        id: Option<&str>,
        date: &str,
        article: Option<&str>,
    ) -> Result<Value> {
        let id = self.id(name, id)?;
        let (master, effective) = self
            .versions(&id, Some(date), |n| {
                (text(n, "법령일련번호"), text(n, "시행일자"))
            })?
            .into_iter()
            .next()
            .ok_or_else(|| Error::lookup("not_found"))?;
        let mut p = params(&[("MST", &master), ("efYd", &effective)]);
        if let Some(article) = article {
            let (major, minor) = article.split_once('의').unwrap_or((article, "0"));
            let major: u16 = major.parse().map_err(|_| Error::value())?;
            let minor: u8 = minor.parse().map_err(|_| Error::value())?;
            p.insert("JO".into(), format!("{major:04}{minor:02}").into());
        }
        self.request("lawService.do", "eflaw", p, |root| {
            let basic = child(root,"기본정보").filter(|&n| !text(n,"법령ID").is_empty()).ok_or_else(|| Error::lookup("invalid_response"))?;
            let mut articles=Vec::new();
            for n in root.children().filter(|n|n.has_tag_name("조문")).flat_map(|n|n.children().filter(|n|n.has_tag_name("조문단위"))) {
                if text(n,"조문여부") != "조문" { continue; }
                let mut label=text(n,"조문번호");
                let branch=text(n,"조문가지번호");
                if !branch.is_empty() && branch.parse::<i64>().map_err(|_| Error::value())? != 0 {
                    label.push('의'); label.push_str(&branch);
                }
                if article.is_some_and(|a| a != label) { continue; }
                let content=n.descendants().filter(|n| n.is_element() && matches!(n.tag_name().name(),"조문내용"|"항내용"|"호내용"|"목내용"|"조문참고자료"))
                    .map(|p|clean(p.text().unwrap_or(""))).filter(|s|!s.is_empty()).collect::<Vec<_>>().join("\n");
                articles.push(json!({"article":label,"title":text(n,"조문제목"),"text":content,"content":data(n)}));
            }
            if article.is_some() && articles.is_empty() { return Err(Error::lookup("article_not_found").with("effective_date",effective)); }
            Ok(json!({"target":"eflaw","title":text(basic,"법령명_한글"),"id":text(basic,"법령ID"),"master_id":master,"as_of":date,"effective_date":text(basic,"시행일자"),"promulgation_date":text(basic,"공포일자"),"link":link("eflaw", &master,&effective),"articles":articles}))
        })
    }

    fn annex(&mut self, master: &str, effective: &str) -> Result<Value> {
        self.request(
            "lawService.do",
            "eflaw",
            params(&[("MST", master), ("efYd", effective)]),
            |root| {
                let annexes = root
                    .children()
                    .filter(|n| n.has_tag_name("부칙"))
                    .flat_map(|n| n.children().filter(Node::is_element))
                    .map(|n| {
                        n.descendants()
                            .filter(Node::is_text)
                            .filter_map(|n| n.text())
                            .collect::<Vec<_>>()
                            .join(" ")
                    })
                    .collect::<Vec<_>>();
                Ok(json!({"annexes":annexes}))
            },
        )
    }

    fn one_search(&mut self, reg: &Registry, args: &Args, target: &str) -> Result<Value> {
        let mut auto = params(&[("display", &args.display.to_string())]);
        if let Some(query) = &args.query {
            auto.insert("query".into(), query.as_str().into());
        }
        let query = target_params(reg, args, target, "list", auto)?;
        self.request("lawSearch.do",target,query,|root| Ok(json!({"target":target,"query":args.query,"total_count":total(root)?,"results":rows(root,target).map(|n|normalize(n,target)).collect::<Vec<_>>()})))
    }

    fn search(&mut self, reg: &Registry, args: &Args) -> Result<Value> {
        let mut result = if !args.target.is_empty() {
            self.one_search(reg, args, &args.target)?
        } else {
            let (mut results, mut per, mut errors, mut count) =
                (Vec::new(), Vec::new(), Vec::new(), 0_i64);
            let mut first = None;
            for target in DEFAULT_TARGETS {
                match self.one_search(reg, args, target) {
                    Ok(mut one) => {
                        let total = one["total_count"].as_i64().unwrap_or(0);
                        count = count.checked_add(total).ok_or_else(Error::value)?;
                        let items = one["results"].as_array_mut().expect("search rows");
                        per.push(
                            json!({"target":target,"total_count":total,"returned":items.len()}),
                        );
                        results.extend(items.drain(..).map(|mut item| {
                            item["target"] = json!(target);
                            item
                        }));
                    }
                    Err(e) => {
                        errors.push(json!({"target":target,"code":e.code,"message":e.message}));
                        if first.is_none() {
                            first = Some(Error::new(e.code, e.message));
                        }
                    }
                }
            }
            if per.is_empty() {
                return Err(first.expect("all failed").with("target_errors", errors));
            }
            let mut result = json!({"target":DEFAULT_TARGETS.join(","),"targets":DEFAULT_TARGETS,"query":args.query,"total_count":count,"results":results,"by_target":per});
            if !errors.is_empty() {
                result["status"] = "partial".into();
                result["target_errors"] = errors.into();
            }
            result
        };
        if args.detail {
            let rows = result["results"].as_array().expect("search rows");
            let want = args.id.as_deref().and_then(some);
            if let Some(chosen) = rows
                .iter()
                .find(|row| want == row["id"].as_str())
                .or_else(|| rows.first())
            {
                let target = if args.target.is_empty() {
                    string(&chosen["target"])
                } else {
                    &args.target
                };
                let id = want.unwrap_or_else(|| string(&chosen["id"]));
                let detail = Args {
                    target: target.into(),
                    id: Some(id.into()),
                    ..Args::default()
                };
                match self.case(reg, &detail) {
                    Ok(body) => result["detail"] = body,
                    Err(e) => {
                        let link = rows
                            .iter()
                            .find(|row| row["id"] == id)
                            .map_or("https://www.law.go.kr/", |row| string(&row["link"]));
                        let error = json!({"target":target,"id":id,"code":e.code,"message":e.message,"link":link});
                        result["status"] = "partial".into();
                        result["detail_error"] = error;
                    }
                }
            }
        }
        Ok(result)
    }

    fn case(&mut self, reg: &Registry, args: &Args) -> Result<Value> {
        let target = args.target.as_str();
        let given = args.id.as_deref().and_then(some);
        if target == "law" && given.is_some() {
            return self.statute(None, given, &today(), None);
        }
        let auto = given.map_or_else(Params::new, |id| params(&[("ID", id)]));
        let query = target_params(reg, args, target, "body", auto)?;
        let id = query
            .get("ID")
            .and_then(Value::as_str)
            .and_then(some)
            .or_else(|| query.get("MST").and_then(Value::as_str).and_then(some))
            .ok_or_else(|| {
                Error::new("missing_params", "필수 파라미터 누락: ID (--id)")
                    .with("missing_params", json!(["ID"]))
            })?
            .to_owned();
        let (id_field, title_field, _) =
            fields(target).ok_or_else(|| Error::lookup("not_found"))?;
        let numbers = ["사건번호", "안건번호", "청구번호"];
        fn first(root: Node<'_, '_>, tags: &[&str]) -> String {
            tags.iter()
                .map(|k| text(root, k))
                .find(|s| !s.is_empty())
                .unwrap_or_default()
        }
        let mut row = self.request("lawService.do",target,query,|root| {
            let title=first(root,&[title_field,"사건명","안건명","제목"]);
            if title.is_empty(){return Err(Error::lookup("not_found"));}
            let question=text(root,"질의요지"); let answer=text(root,"회답"); let number=first(root,&numbers);
            Ok(json!({"target":target,"id":id,"title":title,"case_number":some(&number),"date":first(root,&["선고일자","해석일자","의결일자","등록일"]),"link":link(target,&id,""),"question":some(&question),"answer":some(&answer),"content":data(root)}))
        })?;
        if row["case_number"].is_null() {
            let head = string(&row["title"])
                .split_whitespace()
                .next()
                .unwrap_or("");
            let number = self.request(
                "lawSearch.do",
                target,
                params(&[("query", head), ("display", "100")]),
                |root| {
                    Ok(rows(root, target)
                        .find(|n| text(*n, id_field) == id)
                        .map(|n| first(n, &numbers)))
                },
            )?;
            row["case_number"] = json!(number.filter(|s| !s.is_empty()));
        }
        Ok(row)
    }

    fn alternate(&mut self, reg: &Registry, args: &Args) -> Result<Value> {
        let target = args.target.as_str();
        let kind = if args.command == "search" {
            "list"
        } else {
            "body"
        };
        let guide = reg
            .guide(target, kind, args.operation.as_deref().and_then(some))
            .ok_or_else(|| {
                Error::new("not_found", "등록된 대상/가이드를 확인하세요.").with(
                    "guides",
                    json!(reg
                        .endpoints
                        .iter()
                        .filter(|g| g.target == target)
                        .map(|g| &g.id)
                        .collect::<Vec<_>>()),
                )
            })?;
        let mut auto = params(&[("OC", "true")]);
        auto.extend(guide.fixed_query.clone());
        auto.insert("target".into(), target.into());
        if let Some(query) = args.query.as_deref().and_then(some) {
            auto.insert("query".into(), query.into());
        }
        if kind == "body" {
            if let Some(id) = args.id.as_deref().and_then(some) {
                auto.insert("ID".into(), id.into());
            }
        }
        let mut query = guide_params(
            Some(guide),
            caller_params(args, args.query.as_deref())?,
            &auto,
        )?;
        query.extend(auto.into_iter().filter(|(k, _)| k != "OC"));
        if kind == "list" {
            query.insert("display".into(), args.display.into());
        }
        query.insert("OC".into(), self.key.as_str().into());
        let url = Url::parse(&wire::url(&guide.url, &query)).map_err(|_| Error::value())?;
        let bytes = (self.fetch)(&url)?;
        let body = String::from_utf8_lossy(&bytes);
        if body.trim().is_empty() {
            return Err(
                Error::new("not_found", "법령 API가 빈 본문을 반환했습니다.")
                    .with("resultCode", "empty_body"),
            );
        }
        let mut res = json!({"target":target,"guide":guide.id});
        match query
            .get("type")
            .map_or("XML", string)
            .to_uppercase()
            .as_str()
        {
            "HTML" => {
                res["format"] = "html".into();
                res["html"] = body.as_ref().into();
            }
            "JSON" => {
                res["format"] = "json".into();
                res["response"] = serde_json::from_str(&body).map_err(|_| Error::value())?;
            }
            _ => {
                let bad = || Error::new("http_error", "법령 XML 응답을 확인하세요.");
                let decoded = wire::xml(&bytes).ok_or_else(bad)?;
                let doc = Document::parse(&decoded).map_err(|_| bad())?;
                let root = doc.root_element();
                let code = raw(root, "resultCode");
                if !matches!(code, "" | "00" | "0") {
                    return Err(Error::new(
                        "http_error",
                        some(raw(root, "resultMsg")).unwrap_or(code),
                    )
                    .with("resultCode", code));
                }
                if root.has_tag_name("Response") && raw(root, "result").contains("검증에 실패")
                {
                    return Err(Error::new(
                        "auth_error",
                        "법령 API OC/IP 검증에 실패했습니다.",
                    ));
                }
                let n = raw(root, "totalCnt");
                if n == "0" {
                    return Err(Error::new("not_found", "법령 API 조회 결과가 없습니다.")
                        .with("resultCode", "no_data"));
                }
                let elements = root.children().any(|n| n.is_element());
                let content = if elements {
                    data(root)
                } else {
                    json!(clean(root.text().unwrap_or("")))
                };
                static EMPTY: LazyLock<Regex> =
                    LazyLock::new(|| Regex::new(r"(?i)없습니다|no\s+(?:data|results)").unwrap());
                if !elements && (string(&content).is_empty() || EMPTY.is_match(string(&content))) {
                    return Err(Error::new(
                        "not_found",
                        some(string(&content)).unwrap_or("법령 API 본문에 자료가 없습니다."),
                    )
                    .with("resultCode", "no_data"));
                }
                res["format"] = "xml".into();
                res["response"] = content;
                res["total_count"] = json!(some(n)
                    .map(str::parse::<i64>)
                    .transpose()
                    .map_err(|_| Error::value())?);
            }
        }
        Ok(res)
    }

    fn dispatch(&mut self, reg: &Registry, args: &Args) -> Result<Value> {
        if !args.target.is_empty()
            && (args.operation.as_deref().is_some_and(|v| !v.is_empty())
                || args.target == "eflaw"
                || fields(&args.target).is_none())
        {
            return self.alternate(reg, args);
        }
        let mut result = match args.command.as_str() {
            "search" => self.search(reg, args)?,
            "case" => self.case(reg, args)?,
            "law" => self.statute(
                args.name.as_deref(),
                args.id.as_deref(),
                &args.date,
                args.article.as_deref(),
            )?,
            "history" => {
                let id = self.id(args.name.as_deref(), args.id.as_deref())?;
                let items = self.versions(&id, None, |n| normalize(n, "eflaw"))?;
                json!({"id":id,"results":items})
            }
            _ => unreachable!(),
        };
        if result.get("status").is_none() {
            result["status"] = "success".into();
        }
        Ok(result)
    }
}

fn target_params(
    reg: &Registry,
    args: &Args,
    target: &str,
    kind: &str,
    auto: Params,
) -> Result<Params> {
    let mut all = params(&[("OC", "true"), ("target", target), ("type", "XML")]);
    all.extend(auto.clone());
    let mut query = guide_params(
        reg.guide(target, kind, None),
        caller_params(args, args.query.as_deref())?,
        &all,
    )?;
    query.extend(auto);
    for key in ["OC", "target", "type"] {
        query.shift_remove(key);
    }
    Ok(query)
}

fn caller_params(args: &Args, query: Option<&str>) -> Result<Option<Params>> {
    if args.params.is_empty() {
        return Ok(
            (args.id.as_deref().and_then(some).is_some() || query.and_then(some).is_some())
                .then(Params::new),
        );
    }
    static AUTH: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"(?i)^(?:servicekey|accesskey|apikey|crtfc_key|auth_key|oc|authorization|token|.*secret.*)$").unwrap()
    });
    let mut out = Params::new();
    for arg in &args.params {
        let (name, value) = arg
            .split_once('=')
            .filter(|(n, _)| !n.is_empty() && !AUTH.is_match(n))
            .ok_or_else(|| {
                Error::new(
                    "invalid_params",
                    "파라미터는 인증정보를 제외한 이름=값으로 지정하세요.",
                )
            })?;
        out.insert(name.into(), value.into());
    }
    Ok(Some(out))
}

fn guide_params(guide: Option<&Guide>, given: Option<Params>, auto: &Params) -> Result<Params> {
    let transport = [
        "servicekey",
        "type",
        "_type",
        "format",
        "dataformat",
        "datatype",
        "returntype",
        "resulttype",
        "pageno",
        "numofrows",
        "perpage",
        "page",
    ];
    let sample = given.is_none();
    let mut items = guide.map_or_else(Params::new, |g| {
        g.sample
            .iter()
            .filter(|(k, _)| sample || transport.contains(&k.to_ascii_lowercase().as_str()))
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect()
    });
    items.extend(given.unwrap_or_default());
    for key in ["body", "businesses"] {
        if let Some(value) = items.get_mut(key).filter(|v| v.is_string()) {
            *value = serde_json::from_str(string(value)).map_err(|_| {
                Error::new("invalid_params", format!("{key}는 JSON 형식이어야 합니다."))
            })?;
        }
    }
    if let Some(g) = guide {
        if sample {
            wire::shift_sample(g, &mut items);
        }
        let missing = g
            .params
            .iter()
            .filter(|p| {
                if !p.required {
                    return false;
                }
                let mut path = p
                    .name
                    .replace("[]", ".[]")
                    .split('.')
                    .map(str::to_owned)
                    .collect::<Vec<_>>()
                    .into_iter();
                let Some(k) = path.next() else {
                    return true;
                };
                let Some(v) = items
                    .get("body")
                    .and_then(|v| v.get(&k))
                    .or_else(|| items.get(&k))
                    .or_else(|| auto.get(&k))
                else {
                    return true;
                };
                let mut vals = vec![v];
                let empty = |v: &Value| {
                    v.is_null()
                        || v.as_str() == Some("")
                        || v.as_array().is_some_and(Vec::is_empty)
                        || v.as_object().is_some_and(Map::is_empty)
                };
                if empty(v) {
                    return true;
                }
                for part in path {
                    if part == "[]" {
                        vals = vals
                            .into_iter()
                            .filter_map(Value::as_array)
                            .flatten()
                            .collect();
                    } else {
                        vals = vals.into_iter().map(|v| &v[&part]).collect();
                    }
                    if vals.is_empty() || vals.iter().any(|v| empty(v)) {
                        return true;
                    }
                }
                false
            })
            .map(|p| p.name.as_str())
            .collect::<Vec<_>>();
        if !missing.is_empty() {
            return Err(Error::new(
                "missing_params",
                format!("필수 파라미터 누락: {}", missing.join(", ")),
            )
            .with("missing_params", json!(missing)));
        }
    }
    Ok(items)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preserves_hits_on_partial_search_or_missing_decision() {
        let reg = Registry::default();
        let mut client = Client::new("test".into(), |url: &Url| {
            let target = url.query_pairs().find(|(k, _)| k == "target").unwrap().1;
            if target == "prec" {
                Err(Error::new("timeout", "no answer"))
            } else {
                Ok(b"<Search><totalCnt>0</totalCnt></Search>".to_vec())
            }
        });
        let v = client
            .dispatch(
                &reg,
                &Args {
                    command: "search".into(),
                    ..Args::default()
                },
            )
            .unwrap();
        assert_eq!(v["status"], "partial");
        assert_eq!(v["target_errors"][0]["target"], "prec");
        assert_eq!(v["by_target"].as_array().unwrap().len(), 4);

        let mut client = Client::new("test".into(), |url: &Url| {
            Ok(if url.path().ends_with("lawService.do") {
                b"<Law>none</Law>".to_vec()
            } else {
                "<Search><totalCnt>1</totalCnt><prec><판례일련번호>7</판례일련번호><사건명>T</사건명></prec></Search>".as_bytes().to_vec()
            })
        });
        let v = client
            .dispatch(
                &reg,
                &Args {
                    command: "search".into(),
                    target: "prec".into(),
                    detail: true,
                    ..Args::default()
                },
            )
            .unwrap();
        assert_eq!(v["status"], "partial");
        assert_eq!(v["results"][0]["id"], "7");
        assert_eq!(v["detail_error"]["id"], "7");
        assert!(v.get("detail").is_none());
    }

    #[test]
    fn caller_chooses_its_record_not_the_guide_sample() {
        let reg: Registry = serde_json::from_value(json!({"endpoints":[{
            "target":"elaw", "kind":"body", "id":"example", "title_ko":"법령 영문",
            "url":"https://www.law.go.kr/DRF/lawService.do",
            "sample":{"MST":"sample-master","type":"XML"},
            "fixed_query":{"target":"elaw"}
        }]}))
        .unwrap();
        let mut requests = Vec::new();
        let mut client = Client::new("test".into(), |url: &Url| {
            requests.push(url.query_pairs().into_owned().collect::<IndexMap<_, _>>());
            Ok(b"<Law><a>1</a></Law>".to_vec())
        });
        let mut args = Args {
            command: "case".into(),
            target: "elaw".into(),
            id: Some("001872".into()),
            ..Args::default()
        };
        assert_eq!(client.dispatch(&reg, &args).unwrap()["response"]["a"], "1");
        args.id = None;
        client.dispatch(&reg, &args).unwrap();
        assert_eq!(requests[0]["ID"], "001872");
        assert!(!requests[0].contains_key("MST"));
        assert_eq!(requests[1]["MST"], "sample-master");
    }
}
