# Set up the Sonomill Worker

Read this to install the Sonomill Worker on a second Windows computer (a laptop or an always-on desktop). When and how it is
used (profiles, limits, pause, active hours, fallback to the server or a cloud model) is in [WORKER.md](WORKER.md).
Until 7 Dec 2026 this was called the laptop helper and lived in `laptop-helper/`; see "Moving from the laptop helper" below.

The Worker lets an existing Sonomill server check whether a Windows laptop is free, read its basic power and hardware state, and (when you configure commands) start or stop LM Studio or ComfyUI there. It is optional; Sonomill and its local AI options work without it. The agent uses only Python's standard library and listens on one chosen IPv4 address.

## Setup with a pairing code (since 14 Dec 2026)

The quickest way, with no file to copy:

1. On the Sonomill dashboard, open **Settings > AI and Worker** and press **Pair a Worker**. You get a code such as `K7QM-3XRD`
   that works once, for 10 minutes.
2. On the Worker computer, install Python 3.11 or newer, extract the repository's `worker` folder, and run PowerShell **as
   administrator** in that folder:

   ```powershell
   Set-ExecutionPolicy -Scope Process Bypass -Force
   ./install.ps1 -Server <the address you open the dashboard with, such as 100.x.y.z:4540> -RegisterTask
   ```

   Settings > AI and Worker shows this command with the server's address already filled in, so you can copy it as it is.
   Opened through the Sonomill page's Admin tab, that is the address the page opens with, such as
   `https://your-pc.your-tailnet.ts.net/sonomill`: the installer then pairs through the Sonomill page, which works even
   when the dashboard only listens on the server PC, and the Worker window asks there too. Only when you opened the page on the server itself does it leave
   `<this server>` for you to fill in. Given a bare address such as `your-pc.your-tailnet.ts.net:4540` that doesn't
   answer, the installer tries `https://your-pc.your-tailnet.ts.net/sonomill` next before it gives up. If it still says
   it couldn't reach the server, open the page's address in a browser on the Worker computer first.

3. Type the code when it asks.

The installer then picks this computer's address on the way to the server, sends the code, stores the token it gets back
(never shown), adds the firewall rule for the server's address only, and finds ComfyUI in its usual folders (the portable
build or a git install with a `venv`). The server remembers the Worker's address and port in `config.json`
(`laptop_ip`, `laptop_agent_port`) and its profile. Then turn the laptop switch on in System > Machines. The Worker
check uses that paired address from the next check on, so an older `agent_url` in `covers-gate.json` (below) no longer
matters once a Worker is paired; ComfyUI is looked for at the same address, on the port its `comfy_url` names.

- Without an administrator window the installer prints the one firewall command to run. `-NoFirewall` skips it.
- `-BindAddress` and `-Port` still choose the address and port by hand; `-PairCode` passes the code without asking.
- The code is checked on the server: one use, 10 minutes, 5 wrong tries, private (LAN or Tailscale) addresses only. Only
  its hash is stored. The token travels over the dashboard's own connection, which Tailscale encrypts; on a plain home LAN
  it is plain HTTP like the rest of the dashboard, so prefer the Tailscale address.
- The dashboard must be reachable from the Worker on that address (it listens on this PC's Tailscale address by default).
- The ComfyUI start command listens on `127.0.0.1` and the Worker's address; check `services.json` after installing.

The older path below, with a copied token file, still works.

## Short setup path (copied token)

For basic monitoring and LM Studio control, the minimum setup is:

1. On the Sonomill server, run `python worker/create-token.py`.
2. Copy `worker/worker.token` to the laptop over a private method.
3. On the laptop, run `install.ps1` with its private bind address and the copied token file, then add the firewall rule below restricted to the Sonomill server's address.
4. On the Sonomill server, open **Settings > System > Configuration file** from the server PC and set `laptop_ip` to the laptop's private address. The dashboard's laptop switch remains off until you turn it on.
5. To allow laptop model jobs, add the `laptop` block shown below to `covers-gate.json`. The agent can monitor hardware without custom commands; LM Studio start/stop commands are filled in only when its `lms` CLI is on PATH. ComfyUI needs explicit commands in the laptop's `services.json`.

The token transfer and restricted firewall rule are intentional: the dashboard cannot safely open a port or move a credential between computers for you. The detailed steps below show the exact commands and JSON blocks.

## Network and privacy

Use a Tailscale address or a private LAN address. Do not expose the agent port to the public internet. All agent endpoints require the unique token shared by this Sonomill installation; the status routes can report power, resource use, and names from the process list you ask them to watch. Restrict the chosen port to the Sonomill server with your laptop firewall. The agent bounds concurrent requests and checks watched process names with one process-list command.

Port 8189 is the default. If another laptop helper or service already uses it, leave that service in place and install this helper on a free port such as 8190. The installer checks the selected port before it copies files or changes its scheduled task; the two helpers can then run side by side.

The dashboard's power readings use this helper's port (`LAPTOP_AGENT_PORT`).

The installer does not create a firewall rule. Add one only for the server's private address, for example in an elevated PowerShell window on the laptop:

```powershell
New-NetFirewallRule -DisplayName 'Sonomill Worker from server' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8190 -RemoteAddress <SONOMILL-SERVER-TAILSCALE-IP> -Profile Any
```

This example uses port 8190; change it to the port selected for the agent. Replace the address placeholder with the server's Tailscale IPv4 address. If you use a private LAN instead, use the server's LAN address and a private firewall profile.

## Install the server token

From the Sonomill home folder, create one token for this installation:

```powershell
python worker/create-token.py
```

The script writes `worker/worker.token` and never prints the token. Transfer that file to the laptop through a private method; do not paste its contents into a command, chat, or shared config. The laptop installer copies it into the current Windows user's local app-data folder and restricts its file permissions.

If a token already exists, the command leaves it in place. `--rotate` replaces it and retains the prior token in `worker.token.previous`; update both machines before removing that prior copy.

## Install the Windows agent

On the laptop, install Python 3.11 or newer, extract the repository's `worker` folder, then run PowerShell from that folder:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
./install.ps1 -BindAddress <LAPTOP-TAILSCALE-IP> -TokenFile <PATH-TO-COPIED-TOKEN> -Port 8190 -WorkerProfile laptop -RegisterTask
```

The bind address must be a private LAN or Tailscale IPv4 address assigned to that laptop. The agent refuses public, wildcard, loopback, or unassigned addresses. `-Port` defaults to 8189; choose a free port and keep it consistent with the firewall and server settings. `-RegisterTask` creates a separate current-user logon task and starts it; leave off that switch to install the files without registering a task, then start it with the command printed by the installer. The task is not elevated. The task keeps itself running: it also runs on battery (the server's `require_ac` rule decides whether to use it then), has no time limit, restarts within a minute if it crashes, and re-checks every 5 minutes, so a Worker that was closed (for example by a "clear all apps" script) comes back by itself. It also puts a **Restart Sonomill Worker** shortcut on the desktop for a manual restart (`restart.ps1`). Re-run the installer with `-RegisterTask` to give an existing install these settings.

The installer creates `%LOCALAPPDATA%\SonomillWorker\services.json`. Changes to this file apply on the next `/svc` status or action request; the logon task does not need a restart. If it finds the LM Studio `lms` command on PATH, it fills in `lms server start --port 1234` and `lms server stop`; see the [official start](https://lmstudio.ai/docs/cli/serve/server-start) and [stop](https://lmstudio.ai/docs/cli/serve/server-stop) command references. Review those commands before using them. It does not guess ComfyUI paths or commands. To enable a service, configure its explicit `start` and `stop` arrays. Commands run as the logged-in user, with no shell expansion by the agent. Example shape:

```json
{
  "lmstudio": {
    "port": 1234,
    "start": ["C:\\path\\to\\your\\lmstudio-cli.exe", "<start-arguments>"],
    "stop": ["C:\\path\\to\\your\\lmstudio-cli.exe", "<stop-arguments>"],
    "cwd": ""
  },
  "comfy": {
    "port": 8188,
    "start": [],
    "stop": [],
    "cwd": ""
  }
}
```

Replace example values with commands you have verified locally. A service with an empty or invalid command is unavailable to Sonomill. The agent probes the configured local port and will not kill arbitrary processes; choose a stop command that only stops the service you intend. If you do not need remote start/stop, leave both services unconfigured.

## The Worker window (since 14 Dec 2026)

When you paired with a code (`install.ps1 -Server ... -RegisterTask`), the Start menu gets **Sonomill Worker**. It opens a
small window that says whether the server may send this computer jobs right now (ready, paused, outside its hours or
switched off), with three buttons: **Pause for an hour**, **Pause until I resume** (it becomes **Resume** while paused) and
**Open Settings**, which opens Settings > AI and Worker on the server. A pause also frees the memory of the models Sonomill loaded
here. The rules themselves stay in Settings > AI and Worker on the server; the window only asks the server, using this Worker's
token, and refreshes every 30 seconds. Installs that used a copied token have no server address saved, so re-run the
installer with `-Server` to get the window.

## Keeping the Worker up to date (since 15 Dec 2026)

The Worker's files only change when you run `install.ps1` on it again, so after the server updates it can fall behind.
The Worker now tells the server which files it runs, and Settings > AI and Worker and System > Machines show **Worker files: Up
to date** or **Update recommended**. To update, pull the new Sonomill on the Worker computer and run the installer again
with the same switches you used before (for example `install.ps1 -Server <the server's address> -RegisterTask`). A Worker
installed before 15 Dec can't report its files yet, so it shows **Update recommended** until you do this once; it keeps
working meanwhile.

If the old Worker is still running when you install again, the installer stops it first (since 16 Dec 2026), whatever
folder it ran from. If another program holds the Worker's port, the installer names it and its process number instead;
close that program or pick another port with `-Port`.

## Configure the Sonomill server

Keep the dashboard laptop switch off while setting up. In `dashboard/config.json`, set `laptop_ip` to the laptop's private or Tailscale IPv4 address. Alternatively, set the `SONO_LAPTOP_IP` environment variable for the Sonomill server. This address is used for the laptop's LM Studio and ComfyUI endpoints and the agent. The server uses port 8189 by default; if you chose another port, set `LAPTOP_AGENT_PORT` to that port in the Sonomill server environment (Docker users can set it in `.env`) and set `agent_url` to the same port below. Restart the Sonomill server process after changing the environment value.

Set the `laptop` object in `covers-gate.json` under the Sonomill home folder. Merge these keys into an existing file instead of replacing its cover settings:

```json
{
  "laptop": {
    "agent_url": "http://<LAPTOP-TAILSCALE-IP>:8189",
    "comfy_url": "http://<LAPTOP-TAILSCALE-IP>:8188",
    "blocked_processes": [],
    "net": {"min_mbps": 8, "max_rtt_ms": 250, "probe_kb": 1024}
  }
}
```

Use the same address you bound the laptop agent to. With a pairing code you can skip `agent_url`: a paired Worker is
checked at its paired address. Add process image names such as `game.exe` to `blocked_processes` if those should prevent a laptop model job from starting. The Sonomill server reads the service token from `worker/worker.token`; do not copy a token from another installation.

## Check the connection

On the laptop, run this in PowerShell to check the token-protected status route:

```powershell
$agentToken = (Get-Content "$env:LOCALAPPDATA\SonomillWorker\worker.token" -Raw).Trim()
Invoke-RestMethod -Headers @{ 'X-Agent-Token' = $agentToken } http://<LAPTOP-TAILSCALE-IP>:8190/status
```

It should return JSON with `ac`, `battery_pct`, `idle_sec`, memory, CPU, and available NVIDIA GPU fields. If the address does not answer, check the logon task, that the laptop is awake, the selected address is assigned, and the firewall rule permits the server.

From Sonomill, confirm the laptop dashboard panel can reach it. Once the address, token, and firewall are set, turn the laptop switch on in the dashboard. It can then use the gate checks before laptop jobs; keep the switch off whenever you want Sonomill to make no laptop connection.

## Remove it

On the laptop, run:

```powershell
./uninstall.ps1
```

This unregisters the Sonomill logon task and preserves the local files and token. After checking the folder, pass `-RemoveFiles` to remove the default install folder. If you suspect the token was copied somewhere unintended, rotate it on the Sonomill server and reinstall the new token on the laptop.

## Laptop or desktop

`-WorkerProfile laptop` or `-WorkerProfile desktop` records what kind of computer this is; without it the installer asks
(a computer with a battery is offered "laptop"). The rules themselves live on the server: choose the same profile in
**Settings > AI and Worker** there, as the installer reminds you.

## Moving from the laptop helper

- On the server nothing has to change: it reads `worker/worker.token` and, while that does not exist, the old
  `laptop-helper/laptop-agent.token`. To move the token, copy that file to `worker/worker.token`.
- On the laptop, run the new `worker/install.ps1` with `-RegisterTask` and the same port. It stops the old
  "Sonomill Laptop Agent" task, keeps your `services.json`, starts "Sonomill Worker" and removes the old task.
  Remove the old folder afterwards with `./uninstall.ps1 -Legacy -RemoveFiles`.
- The older v2 agent is retired (9 Dec 2026): the Worker's `/stats` gives GPU watts, clocks, fan, P-state and throttle
  reasons. The dashboard no longer asks a v2 agent at all (14 Dec 2026), and the Worker no longer runs git pulls:
  `-GitPullScript` is gone, so drop it from any saved install command.

