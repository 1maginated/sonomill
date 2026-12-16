"""The Worker installer on a computer that already runs a Worker (16 Dec 2026, owner's real reinstall).

PowerShell isn't available where the tests run, so these read the script: the port holder is looked up before the port
check, our own Worker is stopped by its script name (any install folder, old name too), and anything else is named."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")


class ReinstallOverARunningWorker(unittest.TestCase):
    def test_the_port_holder_is_looked_up_before_the_port_check(self):
        lookup = SCRIPT.index("Get-NetTCPConnection -LocalPort $Port -State Listen")
        probe = SCRIPT.index("[System.Net.Sockets.TcpListener]::new($ip, $Port)")
        self.assertLess(lookup, probe)

    def test_our_own_worker_is_stopped_by_its_script_name(self):
        block = SCRIPT[SCRIPT.index("foreach ($holder in $holders)"):SCRIPT.index("$portProbe = $null")]
        self.assertIn("Win32_Process", block)
        self.assertIn("CommandLine", block)
        # Both names: worker-agent.py today, laptop-agent.py before the 7 Dec rename. No install folder in the test,
        # so a Worker started from any copy (the owner's ran from a downloaded zip) is found.
        self.assertIn(r"-match '(worker-agent|laptop-agent)\.py'", block)
        self.assertNotIn("$InstallDir", block)
        self.assertIn("Stop-Process -Id $holder -Force", block)

    def test_someone_elses_program_is_named_not_stopped(self):
        block = SCRIPT[SCRIPT.index("foreach ($holder in $holders)"):SCRIPT.index("$portProbe = $null")]
        other = block[block.index("} elseif ($proc) {"):]
        self.assertNotIn("Stop-Process", other)
        self.assertIn("$($proc.Name) (process $holder)", other)
        self.assertIn("-Port", other)

    def test_the_last_resort_message_says_how_to_stop_an_old_worker(self):
        probe = SCRIPT[SCRIPT.index("$portProbe = $null"):]
        message = probe[probe.index("} catch {"):probe.index("}\n", probe.index("} catch {") + 10)]
        self.assertIn("Stop-Process -Id (Get-NetTCPConnection -LocalPort $Port -State Listen).OwningProcess", message)
        self.assertIn("-Port", message)

    def test_the_regex_matches_the_real_command_lines(self):
        pattern = re.search(r"-match '([^']+)'", SCRIPT[SCRIPT.index("foreach ($holder in $holders)"):]).group(1)
        rx = re.compile(pattern, re.I)  # PowerShell -match is .NET regex, case-insensitive
        for line in (r'"C:\Python313\pythonw.exe" "C:\Users\me\AppData\Local\SonomillWorker\worker-agent.py"',
                     r'pythonw.exe C:\Users\me\sonomill-main\worker\worker-agent.py --port 8189',
                     r'pythonw.exe "C:\Users\me\AppData\Local\SonomillLaptopAgent\laptop-agent.py"'):
            self.assertTrue(rx.search(line), line)
        for line in (r"python.exe -m http.server 8189", r"C:\Program Files\Other\agent.exe"):
            self.assertFalse(rx.search(line), line)


if __name__ == "__main__":
    unittest.main()
