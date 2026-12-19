- Settings > Covers: cover AI can run on a hosted service with your own key, for a PC with no graphics card. Pick
  "Cloud service" under Where it runs, or keep ComfyUI first and tick "Use the cloud service when ComfyUI is down".
  The first service is Cloudflare Workers AI (its account ID and token go in Settings > Services & keys); only each
  cover's thumbnail and a fixed prompt are sent. Sonomill stops at "Most cloud covers a day" (70 by default, under
  Cloudflare's free daily allowance), and a refused token or a used-up allowance stops it for the night.
