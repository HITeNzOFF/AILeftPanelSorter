fn main() {
    #[cfg(windows)]
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("windows") {
        return;
    }
    #[cfg(windows)]
    winresource::WindowsResource::new()
        .set_icon("assets/logo.ico")
        .set("ProductName", "AI Left Panel Sorter")
        .set("FileDescription", "AI Left Panel Sorter")
        .compile()
        .unwrap();
}
