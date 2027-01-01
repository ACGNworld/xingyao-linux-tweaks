use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{fs, path::PathBuf, process::Command};

pub const PROFILES: [&str; 3] = ["power-saver", "balanced", "performance"];
pub const LABELS: [&str; 3] = ["节能", "均衡", "性能"];
pub const DELAYS: [u64; 6] = [0, 1, 2, 3, 5, 10];
pub fn cached_charge() -> Option<u8> {
    fs::read_to_string("/run/xingyao-charge")
        .ok()?
        .trim()
        .parse()
        .ok()
        .filter(|&n| n <= 100)
}
pub fn charge_label(n: Option<u8>) -> String {
    match n {
        None => "未查询".into(),
        Some(0) => "已关闭".into(),
        Some(n) => format!("{n}%"),
    }
}
pub fn label(p: &str) -> &str {
    PROFILES
        .iter()
        .position(|v| *v == p)
        .map(|i| LABELS[i])
        .unwrap_or(p)
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Plan {
    pub hz: u32,
    pub profile: String,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Config {
    pub auto: bool,
    pub sync: bool,
    pub osd: bool,
    pub delay: u64,
    pub ac: Plan,
    pub battery: Plan,
}
impl Default for Config {
    fn default() -> Self {
        Self {
            auto: true,
            sync: true,
            osd: true,
            delay: 2,
            ac: Plan {
                hz: 120,
                profile: "performance".into(),
            },
            battery: Plan {
                hz: 60,
                profile: "power-saver".into(),
            },
        }
    }
}
impl Config {
    pub fn plan(&self, ac: bool) -> &Plan {
        if ac { &self.ac } else { &self.battery }
    }
    fn path() -> Result<PathBuf> {
        let base = std::env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .or_else(|| std::env::var_os("HOME").map(|s| PathBuf::from(s).join(".config")))
            .context("缺少 HOME")?;
        Ok(base.join("xingyao/config.toml"))
    }
    pub fn load() -> Result<Self> {
        match fs::read_to_string(Self::path()?) {
            Ok(s) => {
                let cfg: Self = toml::from_str(&s)?;
                cfg.validate()?;
                Ok(cfg)
            }
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Self::default()),
            Err(e) => Err(e.into()),
        }
    }
    fn validate(&self) -> Result<()> {
        ensure!(DELAYS.contains(&self.delay), "可选延迟：0/1/2/3/5/10 秒");
        for p in [&self.ac, &self.battery] {
            ensure!(
                matches!(p.hz, 60 | 120) && PROFILES.contains(&p.profile.as_str()),
                "无效的刷新率或性能模式"
            );
        }
        Ok(())
    }
    pub fn save(&self) -> Result<()> {
        self.validate()?;
        let path = Self::path()?;
        fs::create_dir_all(path.parent().unwrap())?;
        let tmp = path.with_extension(format!("tmp-{}", std::process::id()));
        fs::write(&tmp, toml::to_string_pretty(self)?)?;
        fs::rename(tmp, path)?;
        Ok(())
    }
}
pub fn run(name: &str, args: &[&str]) -> Result<String> {
    let out = Command::new(format!("/usr/bin/{name}"))
        .args(args)
        .env("LC_ALL", "C.UTF-8")
        .output()
        .with_context(|| name.to_string())?;
    ensure!(
        out.status.success(),
        "{name} {}: {} {}",
        out.status,
        String::from_utf8_lossy(&out.stderr).trim(),
        String::from_utf8_lossy(&out.stdout).trim()
    );
    Ok(String::from_utf8_lossy(&out.stdout).trim().into())
}
pub fn online() -> Result<bool> {
    match fs::read_to_string("/sys/class/power_supply/ADP1/online")?.trim() {
        "1" => Ok(true),
        "0" => Ok(false),
        _ => bail!("无法识别供电状态"),
    }
}
pub fn profile() -> Result<String> {
    run("powerprofilesctl", &["get"])
}
pub fn ec_mode(request: u8) -> Result<u8> {
    use std::{
        io::{Read, Write},
        os::unix::net::UnixStream,
        time::Duration,
    };
    let mut s = UnixStream::connect("/run/xingyao-mode.sock").context("EC 联动服务不可用")?;
    s.set_read_timeout(Some(Duration::from_secs(5)))?;
    s.write_all(&[request])?;
    let mut result = [0];
    s.read_exact(&mut result)
        .context("EC 回读失败，请检查 xingyao-mode@ 服务日志")?;
    ensure!(
        (1..=3).contains(&result[0]) && (request == 0 || result[0] == request),
        "EC 档位不匹配"
    );
    Ok(result[0])
}
pub fn mode_id(p: &str) -> Result<u8> {
    Ok(PROFILES
        .iter()
        .position(|&v| v == p)
        .context("未知系统模式")? as u8
        + 1)
}
pub fn mode_label(m: u8) -> &'static str {
    match m {
        1 => "办公",
        2 => "均衡",
        3 => "性能",
        _ => "未知",
    }
}
pub fn linked_profile(p: &str, sync: bool) -> Result<()> {
    set_profile(p)?;
    if sync {
        ec_mode(mode_id(p)?)?;
    }
    Ok(())
}
pub fn set_profile(p: &str) -> Result<()> {
    ensure!(PROFILES.contains(&p), "无效模式");
    if profile()? != p {
        if run(
            "qdbus6",
            &[
                "org.kde.Solid.PowerManagement",
                "/org/kde/Solid/PowerManagement/Actions/PowerProfile",
                "org.kde.Solid.PowerManagement.Actions.PowerProfile.setProfile",
                p,
            ],
        )
        .is_err()
        {
            run("powerprofilesctl", &["set", p])?;
        }
        for _ in 0..5 {
            if profile()? == p {
                return Ok(());
            }
            std::thread::sleep(std::time::Duration::from_millis(120));
        }
        bail!("系统未切换至 {p}");
    }
    Ok(())
}

// Only change the active internal panel; mode IDs are assigned by KScreen.
pub fn screen(data: &str, want: Option<u32>) -> Result<(u32, Option<String>)> {
    let obj: Value = serde_json::from_str(data)?;
    let out = obj["outputs"]
        .as_array()
        .context("没有显示器")?
        .iter()
        .find(|o| {
            o["enabled"] == true
                && o["connected"] == true
                && o["name"].as_str().is_some_and(|n| n.starts_with("eDP-"))
        })
        .context("内屏未启用")?;
    let modes = out["modes"].as_array().context("未找到显示模式")?;
    let cur = modes
        .iter()
        .find(|m| m["id"] == out["currentModeId"])
        .context("无当前显示模式")?;
    let hz = |m: &Value| m["refreshRate"].as_f64().unwrap_or_default().round() as u32;
    let now = hz(cur);
    let Some(target) = want else {
        return Ok((now, None));
    };
    ensure!(matches!(target, 60 | 120), "只支持 60/120 Hz");
    if now == target {
        return Ok((now, None));
    }
    let m = modes
        .iter()
        .find(|m| m["size"] == cur["size"] && hz(m) == target)
        .context("当前分辨率不支持目标刷新率")?;
    Ok((
        now,
        Some(format!(
            "output.{}.mode.{}",
            out["id"].as_u64().context("屏幕 ID")?,
            m["id"].as_str().context("模式 ID")?
        )),
    ))
}
pub fn hz() -> Result<u32> {
    Ok(screen(&run("kscreen-doctor", &["-j"])?, None)?.0)
}
#[test]
fn panel_selection() {
    let data = r#"{"outputs":[{"name":"HDMI-A-1","enabled":true,"connected":true},
    {"name":"eDP-1","id":3,"enabled":true,"connected":true,"currentModeId":"1","modes":[
    {"id":"1","refreshRate":120,"size":{"width":2880}},
    {"id":"2","refreshRate":60,"size":{"width":1920}},
    {"id":"3","refreshRate":59.94,"size":{"width":2880}}]}]}"#;
    assert_eq!(
        screen(data, Some(60)).unwrap(),
        (120, Some("output.3.mode.3".into()))
    );
    assert_eq!(screen(data, Some(120)).unwrap(), (120, None));
    assert!(screen(data, Some(144)).is_err());
    assert!(screen(&data.replace("eDP", "DP"), Some(60)).is_err());
}
pub fn refresh(n: u32) -> Result<()> {
    if let (_, Some(arg)) = screen(&run("kscreen-doctor", &["-j"])?, Some(n))? {
        run("kscreen-doctor", &[&arg])?;
        for _ in 0..5 {
            std::thread::sleep(std::time::Duration::from_millis(150));
            if hz()? == n {
                return Ok(());
            }
        }
        bail!("刷新率未切换到 {n} Hz");
    }
    Ok(())
}
pub fn charge(args: &[&str]) -> Result<String> {
    let helper = if std::env::current_exe()?.starts_with("/usr/bin") {
        "/usr/lib/xingyao/xingyao-charge"
    } else {
        "/usr/local/libexec/xingyao-charge"
    };
    ensure!(std::path::Path::new(helper).is_file(), "请先安装限充助手");
    run("pkexec", &[&[helper][..], args].concat())
}
const HELP: &str = "xingyao-ptl-ctl status | tray | monitor | service status
  setup [--remove] (Arch package only)
  profile get | profile ec | profile set power-saver|balanced|performance
  refresh get | refresh set 60|120 | refresh toggle
  config | config auto|sync|osd on|off
  config delay 0|1|2|3|5|10
  config ac|battery 60|120 power-saver|balanced|performance
  charge status | charge set 60|70|80|85|90|95 | charge off | charge restore";

pub fn cli(a: Vec<String>) -> Result<()> {
    let args: Vec<_> = a.iter().map(String::as_str).collect();
    match args.as_slice() {
        [] | ["--help" | "help" | "-h"] => println!("{HELP}"),
        ["setup"] | ["setup", "--remove"] => {
            ensure!(
                std::env::current_exe()? == std::path::Path::new("/usr/bin/xingyao-ptl-ctl"),
                "setup 仅用于 Arch 包，源码安装请使用 ./install.sh"
            );
            let status = Command::new("/usr/lib/xingyao/setup")
                .args(&args[1..])
                .status()?;
            ensure!(status.success(), "服务配置未完成");
        }
        ["tray"] => return crate::tray::start(),
        ["monitor"] => return crate::tray::monitor(),
        ["service", "status"] => println!(
            "{}",
            run(
                "systemctl",
                &[
                    "--user",
                    "show",
                    "xingyao.service",
                    "-p",
                    "ActiveState",
                    "-p",
                    "LoadState"
                ]
            )?
        ),
        ["status"] => {
            let cfg = Config::load()?;
            println!(
                "{}  电池 {}%  {}  {} Hz\n系统模式：{}  自动切换：{}  EC 双向联动：{}  OSD：{}",
                fs::read_to_string("/sys/class/dmi/id/board_name")?.trim(),
                fs::read_to_string("/sys/class/power_supply/BAT0/capacity")?.trim(),
                if online()? { "插电" } else { "电池供电" },
                hz().map(|x| x.to_string()).unwrap_or("?".into()),
                label(&profile()?),
                cfg.auto,
                cfg.sync,
                cfg.osd
            );
            match ec_mode(0) {
                Ok(m) => println!("EC 模式：{}（{m}）", mode_label(m)),
                Err(e) => println!("EC 模式：{e}"),
            }
            for (i, name) in [(0, "PL1"), (1, "PL2")] {
                if let Ok(v) = fs::read_to_string(format!(
                    "/sys/class/powercap/intel-rapl:0/constraint_{i}_power_limit_uw"
                )) {
                    println!("{name}: {} W", v.trim().parse::<f64>()? / 1e6);
                }
            }
            println!(
                "充电上限（最近回读）：{}  切换延迟：{} 秒",
                charge_label(cached_charge()),
                cfg.delay
            );
        }
        ["charge", rest @ ..] => println!("{}", charge(rest)?),
        ["profile", "get"] => println!("{}", profile()?),
        ["profile", "ec"] => {
            let m = ec_mode(0)?;
            println!("{} ({m})", mode_label(m));
        }
        ["profile", "set", p] => linked_profile(p, Config::load()?.sync)?,
        ["refresh", "get"] => println!("{} Hz", hz()?),
        ["refresh", "set", n] => refresh(n.parse()?)?,
        ["refresh", "toggle"] => refresh(if hz()? == 120 { 60 } else { 120 })?,
        ["config"] => println!("{}", toml::to_string_pretty(&Config::load()?)?),
        ["config", "delay", n] => {
            let mut c = Config::load()?;
            c.delay = n.parse()?;
            c.save()?;
        }
        ["config", key, v @ ("on" | "off")] => {
            let mut c = Config::load()?;
            *match *key {
                "auto" => &mut c.auto,
                "sync" => &mut c.sync,
                "osd" => &mut c.osd,
                _ => bail!("{HELP}"),
            } = *v == "on";
            c.save()?;
        }
        ["config", key @ ("ac" | "battery"), h, p] => {
            let mut c = Config::load()?;
            *if *key == "ac" {
                &mut c.ac
            } else {
                &mut c.battery
            } = Plan {
                hz: h.parse()?,
                profile: p.to_string(),
            };
            c.save()?;
        }
        _ => bail!("{HELP}"),
    }
    Ok(())
}
