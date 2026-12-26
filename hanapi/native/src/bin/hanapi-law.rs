#![forbid(unsafe_code)]
// This public binary includes only the law provider, not the search entry or workspace tools.
#[allow(dead_code, unused_imports)]
#[path = "../law_native/mod.rs"]
mod law_native;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let Some(spec) = args.first() else {
        std::process::exit(1);
    };
    std::process::exit(law_native::main(
        &args[1..],
        std::path::Path::new(spec),
        true,
    ));
}
