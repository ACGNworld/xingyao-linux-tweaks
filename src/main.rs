mod control;
mod tray;

fn main() -> anyhow::Result<()> {
    control::cli(std::env::args().skip(1).collect())
}
