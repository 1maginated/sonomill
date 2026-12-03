# Laptop model helper

## Current repository support

The repository includes client-side model and control code (laptop_llm.py, laptop_ctl.py, laptop_switch.py) and a dashboard
panel. It does not include the laptop-hosted agent or a portable installer. A fresh installation therefore cannot use a second
computer through this helper yet.

For new installs, use a model endpoint running on the Sonomill host, such as the same-machine LM Studio or bundled Ollama
options in INSTALL.md. Keep the laptop switch off unless you already manage a compatible agent privately.

## Existing helper contract

The client reads LAPTOP_AGENT_HOST and LAPTOP_AGENT_PORT (default 8189). It sends start/stop requests for supported services
to the agent and authenticates those requests with X-Agent-Token. The server-side token is read from the private
SONO_HOME/laptop-helper/laptop-agent.token file. The agent reports service and hardware status; the model client also gates
jobs on the dashboard switch and on the laptop's current availability.

Those settings describe the existing client contract. They are not a complete installation recipe because the compatible agent
and its scheduled-task installer are not part of this repository.

## Before a portable setup is published

A supported installer needs to create a unique token per Sonomill installation, configure the same token on both machines,
bind the agent only to a private LAN or tailnet address, register and remove its Windows task cleanly, and show a clear health
check in the dashboard. Never reuse another installation's token, host address, or scheduled-task state.
