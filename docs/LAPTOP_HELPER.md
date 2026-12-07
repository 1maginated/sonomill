# Optional Windows laptop helper

When and how the helper's computer is used (profiles, limits, pause, active hours, fallback to the server or a cloud model) is set in [WORKER.md](WORKER.md).

The helper lets an existing Sonomill server check whether a Windows laptop is free, read its basic power and hardware state, and (when you configure commands) start or stop LM Studio or ComfyUI there. It is optional; Sonomill and its local AI options work without it. The agent uses only Python's standard library and listens on one chosen IPv4 address.

## Short setup path

For basic monitoring and LM Studio control, the minimum setup is:

1. On the Sonomill server, run `python laptop-helper/create-token.py`.
2. Copy `laptop-helper/laptop-agent.token` to the laptop over a private method.
3. On the laptop, run `install.ps1` with its private bind address and the copied token file, then add the firewall rule below restricted to the Sonomill server's address.
4. On the Sonomill server, open **Settings > Server config** from the server PC and set `laptop_ip` to the laptop's private address. The dashboard's laptop switch remains off until you turn it on.
5. To allow laptop model jobs, add the `laptop` block shown below to `covers-gate.json`. The agent can monitor hardware without custom commands; LM Studio start/stop commands are filled in only when its `lms` CLI is on PATH. ComfyUI needs explicit commands in the laptop's `services.json`.

The token transfer and restricted firewall rule are intentional: the dashboard cannot safely open a port or move a credential between computers for you. The detailed steps below show the exact commands and JSON blocks.

## Network and privacy

Use a Tailscale address or a private LAN address. Do not expose the agent port to the public internet. All agent endpoints require the unique token shared by this Sonomill installation; the status routes can report power, resource use, and names from the process list you ask them to watch. Restrict the chosen port to the Sonomill server with your laptop firewall. The agent bounds concurrent requests and checks watched process names with one process-list command.

Port 8189 is the default. If another laptop helper or service already uses it, leave that service in place and install this helper on a free port such as 8190. The installer checks the selected port before it copies files or changes its scheduled task; the two helpers can then run side by side.

The existing dashboard Git sync and detailed power readings stay on the legacy agent port 8189 by default. They use `LAPTOP_GIT_AGENT_PORT` if that legacy agent has been moved; keep this separate from `LAPTOP_AGENT_PORT`, which selects this helper for service controls and laptop gates. When both agents run, the power panel prefers the legacy agent's detailed `/stats` response and falls back to the new helper's basic readings.

The installer does not create a firewall rule. Add one only for the server's private address, for example in an elevated PowerShell window on the laptop:

```powershell
New-NetFirewallRule -DisplayName 'Sonomill laptop agent from server' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8190 -RemoteAddress <SONOMILL-SERVER-TAILSCALE-IP> -Profile Any
```

This example uses port 8190; change it to the port selected for the agent. Replace the address placeholder with the server's Tailscale IPv4 address. If you use a private LAN instead, use the server's LAN address and a private firewall profile.

## Install the server token

From the Sonomill home folder, create one token for this installation:

```powershell
python laptop-helper/create-token.py
```

The script writes `laptop-helper/laptop-agent.token` and never prints the token. Transfer that file to the laptop through a private method; do not paste its contents into a command, chat, or shared config. The laptop installer copies it into the current Windows user's local app-data folder and restricts its file permissions.

If a token already exists, the command leaves it in place. `--rotate` replaces it and retains the prior token in `laptop-agent.token.previous`; update both machines before removing that prior copy.

## Install the Windows agent

On the laptop, install Python 3.11 or newer, extract the repository's `laptop-helper` folder, then run PowerShell from that folder:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
./install.ps1 -BindAddress <LAPTOP-TAILSCALE-IP> -TokenFile <PATH-TO-COPIED-TOKEN> -Port 8190 -RegisterTask
```

The bind address must be a private LAN or Tailscale IPv4 address assigned to that laptop. The agent refuses public, wildcard, loopback, or unassigned addresses. `-Port` defaults to 8189; choose a free port and keep it consistent with the firewall and server settings. `-RegisterTask` creates a separate current-user logon task and starts it; leave off that switch to install the files without registering a task, then start it with the command printed by the installer. The task is not elevated.

The installer creates `%LOCALAPPDATA%\SonomillLaptopAgent\services.json`. Changes to this file apply on the next `/svc` status or action request; the logon task does not need a restart. If it finds the LM Studio `lms` command on PATH, it fills in `lms server start --port 1234` and `lms server stop`; see the [official start](https://lmstudio.ai/docs/cli/serve/server-start) and [stop](https://lmstudio.ai/docs/cli/serve/server-stop) command references. Review those commands before using them. It does not guess ComfyUI paths or commands. To enable a service, configure its explicit `start` and `stop` arrays. Commands run as the logged-in user, with no shell expansion by the agent. Example shape:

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

## Configure the Sonomill server

Keep the dashboard laptop switch off while setting up. In `dashboard/config.json`, set `laptop_ip` to the laptop's private or Tailscale IPv4 address. Alternatively, set the `SONO_LAPTOP_IP` environment variable for the Sonomill server. This address is used for the laptop's LM Studio and ComfyUI endpoints and the agent. The server uses port 8189 by default; if you chose another port, set `LAPTOP_AGENT_PORT` to that port in the Sonomill server environment (Docker users can set it in `.env`) and set `agent_url` to the same port below. Restart the Sonomill server process after changing the environment value.

Set the `laptop` object in `covers-gate.json` under the Sonomill home folder. Merge these keys into an existing file instead of replacing its cover settings:

```json
{
  "laptop": {
    "agent_url": "http://<LAPTOP-TAILSCALE-IP>:8190",
    "comfy_url": "http://<LAPTOP-TAILSCALE-IP>:8188",
    "blocked_processes": [],
    "net": {"min_mbps": 8, "max_rtt_ms": 250, "probe_kb": 1024}
  }
}
```

Use the same address you bound the laptop agent to. Add process image names such as `game.exe` to `blocked_processes` if those should prevent a laptop model job from starting. The Sonomill server reads the service token from `laptop-helper/laptop-agent.token`; do not copy a token from another installation.

## Check the connection

On the laptop, run this in PowerShell to check the token-protected status route:

```powershell
$agentToken = (Get-Content "$env:LOCALAPPDATA\SonomillLaptopAgent\laptop-agent.token" -Raw).Trim()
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
