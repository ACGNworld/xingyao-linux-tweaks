//! Privileged PMC2 helper. Never read user configuration or execute other programs.
use anyhow::{Result, bail, ensure};
use std::{
    fs::{self, File},
    os::unix::fs::FileExt,
    time::{Duration, Instant},
};

const SAVE: &str = "/var/lib/xingyao/limit";
const CACHE: &str = "/run/xingyao-charge";

fn limit(s: &str) -> Result<u8> {
    let n = s.parse()?;
    ensure!(
        matches!(n, 60 | 70 | 80 | 85 | 90 | 95),
        "只支持 60/70/80/85/90/95"
    );
    Ok(n)
}

struct Port(File);
impl Port {
    fn read(&self, port: u64) -> Result<u8> {
        let mut b = [0];
        self.0.read_exact_at(&mut b, port)?;
        Ok(b[0])
    }
    fn wait(&self, mask: u8, want: u8) -> Result<()> {
        let start = Instant::now();
        while self.read(0x6c)? & mask != want {
            ensure!(
                start.elapsed() < Duration::from_millis(500),
                "PMC2 超时，检查当前限充状态"
            );
            std::thread::sleep(Duration::from_micros(50));
        }
        Ok(())
    }
    fn command(&self, cmd: u8, data: u8, reply: bool) -> Result<u8> {
        for _ in 0..16 {
            if self.read(0x6c)? & 1 == 0 {
                break;
            }
            self.read(0x68)?;
        }
        self.wait(3, 0)?;
        self.0.write_all_at(&[cmd], 0x6c)?;
        self.wait(2, 0)?;
        self.0.write_all_at(&[data], 0x68)?;
        if !reply {
            return Ok(0);
        }
        self.wait(1, 1)?;
        self.read(0x68)
    }
}

fn apply(mut cmd: impl FnMut(u8, u8, bool) -> Result<u8>, target: Option<u8>) -> Result<(u8, u8)> {
    fn state(cmd: &mut impl FnMut(u8, u8, bool) -> Result<u8>) -> Result<(bool, u8, u8)> {
        let s = cmd(0xf1, 0x12, true)?;
        ensure!(s <= 1, "未知 EC 状态 {s}");
        Ok((s == 1, cmd(0xf1, 0x13, true)?, cmd(0xf1, 0x14, true)?))
    }
    let (mut on, mut t1, mut t2) = state(&mut cmd)?;
    if let Some(n) = target {
        if n == 0 {
            if on {
                cmd(0xf1, 0x10, false)?;
            }
        } else {
            for (op, current, new) in [(0xf2, t1, n), (0xf3, t2, 100)] {
                if current != new {
                    ensure!(cmd(op, new, true)? == new, "EC 返回值不匹配");
                }
            }
            (on, t1, t2) = state(&mut cmd)?;
            ensure!((t1, t2) == (n, 100), "阈值回读失败");
            if !on {
                cmd(0xf1, 0x11, false)?;
            }
        }
        (on, t1, t2) = state(&mut cmd)?;
        ensure!(
            if n == 0 {
                !on
            } else {
                on && (t1, t2) == (n, 100)
            },
            "限充状态校验失败"
        );
    }
    ensure!(!on || (1..=100).contains(&t1), "限充上限无效");
    Ok((if on { t1 } else { 0 }, t2))
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let (target, save) = match args.as_slice() {
        [s] if s == "status" => (None, false),
        [s] if s == "off" => (Some(0), true),
        [s, v] if s == "set" => (Some(limit(v)?), true),
        [s] if s == "restore" => {
            let saved = fs::read_to_string(SAVE)?;
            (
                Some(if saved.trim() == "off" {
                    0
                } else {
                    limit(saved.trim())?
                }),
                false,
            )
        }
        _ => bail!("charge status | set 80 | off | restore"),
    };
    ensure!(
        fs::read_to_string("/sys/class/dmi/id/board_name")?.trim() == "XINGYAO Series-P916F-PTL"
            && fs::read_to_string("/sys/class/dmi/id/board_vendor")?.trim() == "MECHREVO",
        "主板不匹配"
    );
    let port = Port(File::options().read(true).write(true).open("/dev/port")?);
    port.0.try_lock()?;
    if target.is_some()
        && let Err(e) = fs::remove_file(CACHE)
        && e.kind() != std::io::ErrorKind::NotFound
    {
        return Err(e.into());
    }
    let (actual, t2) = apply(|a, b, c| port.command(a, b, c), target)?;
    let cache_tmp = format!("{CACHE}.tmp");
    fs::write(&cache_tmp, actual.to_string())?;
    fs::rename(cache_tmp, CACHE)?;
    if save {
        fs::create_dir_all("/var/lib/xingyao")?;
        let tmp = format!("{SAVE}.tmp");
        fs::write(
            &tmp,
            if target == Some(0) {
                "off".into()
            } else {
                target.unwrap().to_string()
            },
        )?;
        fs::rename(tmp, SAVE)?;
    }
    if actual == 0 {
        println!("已关闭限充");
    } else {
        println!("充电上限 {actual}%（T2={t2}%）");
    }
    Ok(())
}

#[test]
fn simulated_ec() {
    let mut regs = [0, 60, 90];
    let mut ec = |cmd: u8, data: u8, reply: bool| {
        match cmd {
            0xf1 if reply => return Ok(regs[(data - 0x12) as usize]),
            0xf1 => regs[0] = data - 0x10,
            0xf2 => regs[1] = data,
            0xf3 => regs[2] = data,
            _ => panic!(),
        }
        Ok(data)
    };
    assert_eq!(apply(&mut ec, Some(80)).unwrap(), (80, 100));
    assert_eq!(apply(&mut ec, None).unwrap(), (80, 100));
    assert_eq!(apply(&mut ec, Some(0)).unwrap().0, 0);
    assert_eq!(apply(&mut ec, Some(70)).unwrap(), (70, 100));
    assert!(apply(|_, _, _| Ok(255), Some(80)).is_err());
    assert!(limit("101").is_err());
}
