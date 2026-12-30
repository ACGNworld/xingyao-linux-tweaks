//! One systemd socket request. 0 reads GPFM; 1..3 select a PTL firmware preset.
use anyhow::{Context, Result, bail, ensure};
use std::{
    fs,
    io::{Read, Write},
    thread,
    time::Duration,
};

fn reply(s: &str) -> Result<(u8, u8)> {
    let buf = s.split('{').nth(2).context("WMI response")?;
    let mut values = buf.split(',');
    let mut byte = || -> Result<u8> {
        let h = values
            .next()
            .and_then(|x| x.trim().strip_prefix("0x"))
            .context("WMI byte")?;
        Ok(u8::from_str_radix(h, 16)?)
    };
    Ok((byte()?, byte()?))
}
fn call(arg: u32) -> Result<(u8, u8)> {
    fs::write("/sys/kernel/debug/huawei-wmi/arg", format!("0x{arg:x}\n"))?;
    reply(&fs::read_to_string("/sys/kernel/debug/huawei-wmi/call")?)
}
fn get() -> Result<u8> {
    let (status, mode) = call(0x0903)?;
    ensure!(
        status == 0 && (1..=3).contains(&mode),
        "GPFM: {status}/{mode}"
    );
    Ok(mode)
}
fn main() -> Result<()> {
    let mut request = [0];
    std::io::stdin().read_exact(&mut request)?;
    let target = request[0];
    ensure!(target <= 3, "invalid mode");
    for (file, value) in [
        ("board_vendor", "MECHREVO"),
        ("board_name", "XINGYAO Series-P916F-PTL"),
        ("bios_version", "1.00"),
    ] {
        ensure!(
            fs::read_to_string(format!("/sys/class/dmi/id/{file}"))?.trim() == value,
            "unverified {file}"
        );
    }
    let lock = fs::File::options()
        .create(true)
        .truncate(false)
        .write(true)
        .open("/run/xingyao-mode.lock")?;
    lock.lock()?;
    let current = get()?;
    let mut out = std::io::stdout();
    if target == 0 || current == target {
        out.write_all(&[current])?;
        return Ok(());
    }
    // SECD has no explicit success return. This BIOS echoes the command byte.
    let (status, _) = call(0x0a03 | (u32::from(target) << 16))?;
    ensure!(status == 0 || status == 0x93 + target, "SPFM: {status}");
    for _ in 0..10 {
        thread::sleep(Duration::from_millis(60));
        if get()? == target {
            out.write_all(&[target])?;
            return Ok(());
        }
    }
    bail!("GPFM did not confirm mode {target}")
}
#[test]
fn parse() {
    assert_eq!(reply("[{0x00,0x00},{0x00,0x03,0x00}]").unwrap(), (0, 3));
    assert!(reply("[]").is_err());
}
