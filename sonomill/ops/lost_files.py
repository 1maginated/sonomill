r"""Files a scheduled job on this computer needs that are gone (24 Dec 2026). Read-only.

A server's own scripts can lean on a Sonomill file by name: a Windows task starts it, or a script of yours imports it. When an
update moves that file into the sonomill package, the job breaks, and nothing said so: on one server a lookup job failed every
night for ten days while Task Scheduler showed "success", because the script that starts it ends with 0 whatever happens.

This starts from every enabled job (Windows tasks, or "extra_jobs" in schedule.json when Sonomill's own scheduler runs), reads
the .ps1, .bat and .py files it starts, and the ones those start, and looks for two things:

    a script started by its path that isn't there
    an old Sonomill name (sonomill/moved.py) that is started or imported and has no file any more

It only reports what it is sure of. Left out: comments, names in log texts and labels, a file the script itself tests for
(Test-Path), copies, or runs in a "try { } catch { }" of one line, an import with an "except ImportError", and a path built
from something it can't work out.

The health check "missing job files" shows what is gone now. The updater asks the same question about the version it is about
to install (after_update), and says so before anything changes.

    python -m sonomill.ops.lost_files               what is gone now, with the full paths
    python -m sonomill.ops.lost_files v0.4.1        what would be gone after an update to that version
"""
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import sonomill.ops  # noqa: F401  (puts the app folder on the import path)
import sonopaths  # noqa: E402

DEPTH = 4                                    # a task > a script > the script that starts > the .py > what it imports
MAX_BYTES = 1_000_000
SCRIPTS = (".py", ".pyw", ".ps1", ".bat", ".cmd")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ------------------------------------------------------------------------------------------------ the jobs
def windows_tasks(run=subprocess.run):
    """Enabled Windows tasks that name the app or the music folder: [{"n": name, "r": last result, "t": last run, "old": True
    when the command itself names one, "a": [{"x": program, "g": arguments, "w": start in}]}]. Raises when it can't be read."""
    own = "|".join(re.escape(str(p)).replace("'", "''") for p in (sonopaths.NAV, sonopaths.MUSIC))
    ps = ("$q='navidrome|D:.Music'; $all=$q+'|" + own + "'; "
          "Get-ScheduledTask | Where-Object { $_.State -ne 'Disabled' -and (($_.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments + ' ' + $_.WorkingDirectory }) -match $all) } | "
          "ForEach-Object { $i = $_ | Get-ScheduledTaskInfo; [pscustomobject]@{n=$_.TaskName; r=$i.LastTaskResult; t=$i.LastRunTime.ToString('s'); "
          "old=[bool](($_.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments }) -match $q); "
          "a=@($_.Actions | ForEach-Object { [pscustomobject]@{x=$_.Execute; g=$_.Arguments; w=$_.WorkingDirectory} })} } | ConvertTo-Json -Compress -Depth 4")
    out = run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW).stdout.strip()
    data = json.loads(out) if out else []
    return data if isinstance(data, list) else [data]


def _own_jobs():
    """The server's own jobs in schedule.json, for Sonomill's scheduler: it skips a step whose script is gone, without a word."""
    from sonomill.ops import scheduler as S
    user = S._read(S.USER_FILE) or {}
    over, last, out = user.get("jobs") or {}, (S.read_status() or {}).get("jobs") or {}, []
    for j in user.get("extra_jobs") or []:
        if not (over.get(j["name"]) or {}).get("enabled", j.get("enabled", True)):
            continue
        ran = {s.get("step") for s in (last.get(j["name"]) or {}).get("steps") or [] if s.get("state") != "not installed"}
        files = [(s.get("name"), S._script(s)) for s in j.get("steps") or [] if not S._moved(s["run"])]
        # in Docker the scheduler may see a folder that this container doesn't: a step it ran has its file
        out.append({"n": j.get("title") or j["name"], "files": [str(p) for n, p in files if p.exists() or (n not in ran and p.parent.is_dir())]})
    return out


def jobs(tasks=None):
    """What to start from: [{"n": name, "a": [...]} or {"n": name, "files": [...]}]."""
    if getattr(sonopaths, "SCHEDULER", "windows") == "builtin":
        return _own_jobs()
    return tasks if tasks is not None else (windows_tasks() if os.name == "nt" else [])


# ------------------------------------------------------------------------------------------------ the files, now or after an update
def _norm(p):
    return os.path.normcase(os.path.normpath(str(p).replace("\\", "/")))


class Disk:
    """The files as they are now."""
    def __init__(self, app=None):
        self.app = str(app or sonopaths.NAV).replace("\\", "/")
        self.gone = set()

    def exists(self, p):
        """False only when the file is really not there. A folder this account can't read, or a drive that isn't connected,
        says nothing about the file."""
        try:
            os.stat(p)
            return True
        except (FileNotFoundError, NotADirectoryError):
            return not os.path.isdir(os.path.splitdrive(os.path.abspath(p))[0] + os.sep)
        except (OSError, ValueError):
            return True

    def read(self, p):
        try:
            if os.path.getsize(p) > MAX_BYTES:
                return ""
            return Path(p).read_bytes().decode("utf-8-sig", "replace")
        except OSError:
            return ""

    def moved(self):
        """{old file name: module} as this version has it."""
        try:
            for node in ast.parse(self.read(self.app + "/sonomill/moved.py")).body:
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "MOVED":
                    return ast.literal_eval(node.value)
        except (SyntaxError, ValueError):
            pass
        from sonomill.moved import MOVED
        return MOVED


class After(Disk):
    """The files as they will be once `tag` is checked out in the app folder."""
    def __init__(self, tag, app=None, git=None):
        super().__init__(app)
        self.tag, self.new = tag, {}
        self.git = git or self._git
        for line in self.git("diff", "--no-renames", "--name-status", "HEAD", tag).split("\n"):
            kind, _tab, rel = line.strip().partition("\t")
            if rel:
                p = _norm(self.app + "/" + rel)
                self.gone.add(p) if kind == "D" else self.new.__setitem__(p, rel)

    def _git(self, *args):
        p = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=self.app, capture_output=True, timeout=120, creationflags=NO_WINDOW)
        if p.returncode:
            raise OSError("git %s failed" % args[0])
        return p.stdout.decode("utf-8", "replace")

    def exists(self, p):
        n = _norm(p)
        return n not in self.gone and (n in self.new or super().exists(p))

    def read(self, p):
        n = _norm(p)
        if n in self.gone:
            return ""
        return self.git("show", "%s:%s" % (self.tag, self.new[n])).lstrip("\ufeff") if n in self.new else super().read(p)


# ------------------------------------------------------------------------------------------------ reading a script
# A line becomes tokens (kind, value, as written): kind "s" is a string or a word whose value is known, "v" a value that isn't,
# "o" one sign. "as written" is empty for a string in quotes or a worked-out value, "$name" for a variable, else the word.
_VAR = re.compile(r"\$(?:\{(\w+)\}|(\w+))(\.[A-Za-z]\w*|:\w+|\[)?")
_SIGNS = "()+,;{}|&=[]"


def _fill(text, known, quoted):
    """text with the variables in it replaced, or None when one isn't known."""
    if "$(" in text:
        return None
    bad = []

    def one(m):
        name = (m.group(1) or m.group(2)).lower()
        more = m.group(3) or ""
        if name not in known or (more and not (quoted and more[0] == ".")):      # "$name.txt" is text, $name.Length isn't
            bad.append(name)
            return ""
        return known[name] + more
    out = _VAR.sub(one, text)
    return None if bad else out


def _tokens(line, known, shell):
    """shell: "ps1" (PowerShell) or "cmd" (a command line or a batch file)."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c.isspace():
            i += 1
        elif c == "#" and shell == "ps1":
            break
        elif c == '"' or (c == "'" and shell == "ps1"):
            j, buf = i + 1, ""
            while j < n:
                if line[j] == "`" and c == '"' and shell == "ps1" and j + 1 < n:
                    buf += line[j + 1]
                    j += 2
                elif line[j] == c and line[j + 1:j + 2] == c and shell == "ps1":
                    buf += c
                    j += 2
                elif line[j] == c:
                    break
                else:
                    buf += line[j]
                    j += 1
            v = _fill(buf, known, True) if c == '"' and shell == "ps1" else buf
            out.append(("s", v, "") if v is not None else ("v", "", ""))
            i = j + 1
        elif c in _SIGNS and not (shell == "cmd" and c not in "&|"):
            out.append(("o", c, ""))
            i += 1
        else:
            stop = (_SIGNS if shell == "ps1" else "&|") + "\"'"[:2 if shell == "ps1" else 1]
            j = i
            while j < n and not line[j].isspace() and line[j] not in stop:
                j += 1
            word = line[i:j]
            v = _fill(word, known, False) if shell == "ps1" and "$" in word else word
            out.append(("v" if v is None else "s", v or "", word))
            i = max(j, i + 1)
    return out


def _is(tok, sign):
    return tok[0] == "o" and tok[1] == sign


def _reduce(t):
    """Joins 'a' + 'b', drops the brackets round one value, and works out Join-Path and Split-Path."""
    changed = True
    while changed:
        changed = False
        for i in range(len(t)):
            a = t[i]
            if i + 2 < len(t) and a[0] in "sv" and _is(t[i + 1], "+") and t[i + 2][0] in "sv":
                b = t[i + 2]
                new, k = (("s", a[1] + b[1], "") if a[0] == b[0] == "s" else ("v", "", "")), 3
            elif i + 2 < len(t) and _is(a, "(") and t[i + 1][0] in "sv" and _is(t[i + 2], ")"):
                new, k = t[i + 1][:2] + ("",), 3
            elif a[0] == "s" and a[2].lower() in ("join-path", "split-path"):
                k, vals = 1, []
                want = 2 if a[2].lower() == "join-path" else 1
                while i + k < len(t) and len(vals) < want and t[i + k][0] in "sv":
                    if not (t[i + k][0] == "s" and t[i + k][2].startswith("-")):
                        vals.append(t[i + k])
                    elif t[i + k][2].lower() not in ("-path", "-childpath", "-parent"):
                        vals.append(("v", "", ""))
                    k += 1
                if len(vals) < want:
                    continue                         # its value is still in brackets: next round
                if any(v[0] == "v" for v in vals):
                    new = ("v", "", "")
                elif i + k < len(t) and t[i + k][0] == "s" and t[i + k][2].startswith("-") and t[i + k][2].lower() != "-parent":
                    new, k = ("v", "", ""), k + 1    # Split-Path x -Leaf, Join-Path x y -Resolve
                elif want == 2:
                    new = ("s", vals[0][1].rstrip("\\/") + "/" + vals[1][1].lstrip("\\/"), "")
                else:
                    if i + k < len(t) and t[i + k][0] == "s" and t[i + k][2].lower() == "-parent":
                        k += 1
                    new = ("s", vals[0][1].replace("\\", "/").rstrip("/").rpartition("/")[0], "")
            else:
                continue
            t[i:i + k] = [new]
            changed = True
            break
    return t


def _absolute(p):
    return bool(re.match(r"(?:[A-Za-z]:)?/", p))


_PYTHON = re.compile(r"(?:^|[\\/])py(?:thon)?w?[\d.]*(?:\.exe)?$", re.I)
_NOT_RUN = re.compile(r"^(?:\w*log\w*|write-\w+|echo|rem|out-\w+|(?:remove|copy|move|rename|get|set|add|clear|new)-(?:item|content)\w*|del|copy|move|ren|type|"
                      r"select-string|test-path|split-path|resolve-path|throw)$", re.I)
_CD = re.compile(r"^(?:set-location|push-location|cd|chdir|pushd|sl)$", re.I)


class _Script:
    """What one script (or one command line) starts: .starts = [path or bare name], .modules = [sonomill module]."""
    def __init__(self, folder=None, cwd=None, homes=()):
        self.starts, self.modules, self.tested = [], [], set()
        self.folder, self.cwds, self.lost_dir = folder, [cwd] if cwd else [], False
        self.known, self.homes, self.guessed = {}, dict(homes), []

    def _value(self, tok, before):
        """Notes a script file this value starts. before: the tokens in front of it, for a name without a folder."""
        v = tok[1].strip().replace("\\", "/")
        if not v.lower().endswith(SCRIPTS):
            if " " in v and re.search(r"\.(?:py|pyw|ps1|bat|cmd)\b|\s-m\s", v, re.I) and not tok[2]:
                self._string(v, before)              # arguments in one string: '-File C:\x\y.ps1'
            return
        if _absolute(v) and not re.search(r"\.\w+\s|\s/|\s[A-Za-z]:/", v):
            self.starts.append(v)
        elif " " in v and not tok[2]:
            self._string(v, before)
        elif re.match(r"^[\w.-]+(?:/[\w.-]+)*$", v):
            i = len(before) - 1
            while i >= 0 and before[i][0] == "s" and re.match(r"^-[A-Za-z]$|^-X$|^utf8$|^-Wignore$", before[i][1]) and before[i][1] not in ("-m", "-c"):
                i -= 1
            b = before[i] if i >= 0 else ("o", "", "")
            runner = (b[0] == "s" and (_PYTHON.search(b[1]) or b[1].lower() in ("-file", "-f"))) or re.match(r"(?i)\$?\{?py", b[2]) or \
                (_is(b, "&") and not v.lower().endswith((".py", ".pyw")))
            if runner or (v.startswith("./") and i < 0):
                self.starts.append(v[2:] if v.startswith("./") else v)

    def _string(self, v, before):
        python = any(x[0] == "s" and _PYTHON.search(x[1]) or re.match(r"(?i)\$\{?py", x[2]) for x in before)
        self.command("python " + v if python and re.match(r"-[A-Za-z]\s|[\w./-]+\.pyw?\b", v) else v)

    def _part(self, t):
        """One command (between ; | { } and the like)."""
        at = next((i for i, x in enumerate(t[:5]) if _is(x, "=")), -1)
        t = t[at + 1:]                               # $out = Get-Content ... starts with Get-Content
        words = [x for x in t if x[0] != "o"]
        first = words[0][1] if words and words[0][0] == "s" else ""
        for i, tok in enumerate(t[:-1]):
            if tok[0] == "s" and tok[1] == "-m" and t[i + 1][0] == "s" and re.match(r"^(?:sonomill|sonoweb)(?:\.\w+)+$", t[i + 1][1]):
                self.modules.append(t[i + 1][1])
            if tok[0] == "s" and tok[2].lower() == "-workingdirectory":
                self._cd(t[i + 1])
        if re.match(_CD, first):
            rest = [w for w in words[1:] if not w[2].startswith("-") and w[1].lower() != "/d"]
            if rest:
                self._cd(rest[0])
            return
        for i, tok in enumerate(t):
            if tok[0] == "s" and tok[2].lower() == "test-path":
                self.tested |= {_norm(x[1]) for x in t[i + 1:] if x[0] == "s"}
        if _NOT_RUN.match(first):
            return
        for i, tok in enumerate(t):
            told = next((x[2] for x in reversed(t[:i]) if x[0] != "o" and x[2].lower() not in ("-path", "-literalpath")), "")
            if tok[0] == "s" and not _NOT_RUN.match(told):
                self._value(tok, t[:i])

    def _cd(self, tok):
        if tok[0] == "s" and _absolute(tok[1].replace("\\", "/")):
            self.cwds.append(tok[1].replace("\\", "/"))
        else:
            self.lost_dir = True

    def _parts(self, t, signs):
        part = []
        for tok in t:
            if tok[0] == "o" and tok[1] in signs:
                self._part(part)
                part = [tok] if tok[1] == "&" else []
            else:
                part.append(tok)
        self._part(part)

    def command(self, text):
        self._parts(_tokens(os.path.expandvars(text), {}, "cmd"), "&|")
        return self

    def batch(self, text):
        here = (self.folder or "").rstrip("/") + "/"
        for line in text.splitlines():
            line = line.strip().lstrip("@")
            if not re.match(r"(?i)rem\b|::|if\s", line):
                self.command(line.replace("%~dp0", here))
        return self

    def _variables(self, lines, fixed):
        """Reads $name = value lines into self.known. One that gets two different values, or one that can't be worked out, is
        not known. -> ({name: values seen}, names that aren't known)"""
        values, unsure = {}, set()
        for line in lines:
            t = _reduce(_tokens(line, self.known, "ps1"))
            for i in range(len(t) - 2):
                m = re.match(r"^\$(?:\w+:)?(\w+)$", t[i][2])
                add = _is(t[i + 1], "+") and _is(t[i + 2], "=")
                if not m or not (add or _is(t[i + 1], "=")) or m.group(1).lower() in fixed:
                    continue
                name, v = m.group(1).lower(), t[i + 2]
                alone = not add and v[0] == "s" and (v[2] == "" or v[2].startswith("$")) and (i + 3 == len(t) or t[i + 3][0] == "o" and t[i + 3][1] in ",);}")
                if alone or add:
                    values.setdefault(name, []).append("?" if add else v[1])
                if not alone or name in unsure or len(set(values[name])) > 1:
                    unsure.add(name)
                    self.known.pop(name, None)
                else:
                    self.known[name] = v[1]
        return values, unsure

    def powershell(self, text):
        text = re.sub(r"<#.*?#>", "", text, flags=re.S)
        text = re.sub(r"`\r?\n", " ", text)
        lines = text.splitlines()
        self.known = {"psscriptroot": self.folder or ""}
        values, unsure = self._variables(lines, ())
        # Sonomill's own scripts look for the app folder ($Nav) and the music folder ($Music) in a few ways, so neither has one
        # plain value. Take the folder it ends up with; follow() then only trusts old Sonomill names in it.
        for name, home in self.homes.items():
            if name in unsure and {_norm(v) for v in values.get(name, ())} <= {_norm(self.folder or home), _norm(home)}:
                self.guessed.append(home)
                self.known[name] = home
        if self.guessed:
            self._variables(lines, set(self.homes))
        for line in lines:
            if re.match(r"\s*try\s*\{.*\}\s*catch\s*\{\s*\}\s*$", line):
                continue                             # it doesn't mind when this fails
            t = _reduce(_tokens(line, self.known, "ps1"))
            if len(t) == 3 and _is(t[1], "=") and t[2][0] == "s":
                continue                             # a variable: what counts is where it is used
            self._parts(t, ";|{}&")
        return self


def _python_needs(text, moved):
    """(names it imports, old Sonomill files it starts, folders it adds to the path). An import that may fail is left out."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return [], [], []
    names, files, dirs, soft = [], [], [], set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            caught = {getattr(x, "id", "") for h in node.handlers for x in ast.walk(h.type or ast.Name("Exception"))}
            if caught & {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}:
                soft |= {id(x) for part in node.body for x in ast.walk(part)}
    texts = lambda n: [x.value for x in ast.walk(n) if isinstance(x, ast.Constant) and isinstance(x.value, str)]  # noqa: E731
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and id(node) not in soft:
            names += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module and id(node) not in soft:
            names.append(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("insert", "append") \
                and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "path":
            dirs += texts(node)
        elif isinstance(node, (ast.List, ast.Tuple)) and node.elts:           # [sys.executable, "x.py", ...]
            first = node.elts[0]
            word = first.attr if isinstance(first, ast.Attribute) else getattr(first, "id", "") or str(getattr(first, "value", ""))
            if re.match(r"(?i)executable$|py", word) or _PYTHON.search(word):
                for e in node.elts[1:]:
                    files += [t.replace("\\", "/").rpartition("/")[2] for t in texts(e)]
    return names, [f for f in files if f in moved], dirs


# ------------------------------------------------------------------------------------------------ the search
def find(start=None, files=None, music=None):
    """[{"job", "file", "in", "use", "path"}]: job = who needs it, file = what is gone, in = the script that names it ("" when
    the job itself does), use = what to write instead (a sonomill module, or "" when Sonomill has none), import = by import."""
    files = files or Disk()
    app = files.app
    music = str(music or sonopaths.MUSIC).replace("\\", "/")
    moved = files.moved()
    stems = {n[:-3]: n for n in moved if re.match(r"^\w+\.py$", n)}
    dropped = {os.path.basename(p)[:-3] for p in files.gone if p.endswith(".py") and _norm(os.path.dirname(p)) == _norm(app)}
    out, seen = [], set()

    def lost(job, name, where, path, imported=False):
        key = (job, name.lower(), _norm(where) if where else "")
        if key not in seen:
            seen.add(key)
            base = name.replace("\\", "/").rpartition("/")[2]
            out.append({"job": job, "file": base, "in": os.path.basename(where) if where else "", "use": moved.get(base, ""), "import": imported,
                        "path": path or name, "script": where or ""})

    def places(folder, more):
        return [str(d).replace("\\", "/") for d in [*more, folder, app, music] if d]

    def follow(job, s, where, folder, depth, met):
        here = places(folder, s.cwds)
        for m in s.modules:
            p = "%s/%s" % (app, m.replace(".", "/"))
            if not files.exists(p + ".py") and not files.exists(p + "/__init__.py") and not files.exists(p + "/__main__.py"):
                lost(job, m, where, p + ".py")
        for v in s.starts:
            if _absolute(v):
                there = v if files.exists(v) else None
            else:
                there = next((d + "/" + v for d in here if files.exists(d + "/" + v)), None)
                if there is None and s.lost_dir:
                    continue                             # started from a folder that isn't known: it may well be there
                if there is None and not where and not s.cwds:
                    continue                             # a task without "Start in"
            if there:
                script(job, there, depth + 1, met)
            elif _norm(v) not in s.tested and not (any(_norm(v).startswith(_norm(g)) for g in s.guessed) and (os.path.basename(v) not in moved or
                                                   any(files.exists(d + "/" + os.path.basename(v)) for d in here))):
                lost(job, v, where, v if _absolute(v) else "")

    def script(job, path, depth, met):
        if depth > DEPTH or _norm(path) in met:
            return
        met.add(_norm(path))
        folder, ext = path.replace("\\", "/").rpartition("/")[0], os.path.splitext(path)[1].lower()
        text = files.read(path)
        if ext == ".ps1":
            follow(job, _Script(folder, homes=(("nav", app), ("music", music))).powershell(text), path, folder, depth, met)
        elif ext in (".bat", ".cmd"):
            follow(job, _Script(folder).batch(text), path, folder, depth, met)
        elif ext in (".py", ".pyw"):
            names, started, dirs = _python_needs(text, moved)
            here = places(folder, [])
            here += [d for d in sys.path if "-packages" in d]
            here += [d if _absolute(d.replace("\\", "/")) else b + "/" + d for d in dirs for b in (folder, app)]
            for n in dict.fromkeys(names):
                there = next((d + "/" + n + ".py" for d in here if files.exists(d + "/" + n + ".py")), None)
                if there:
                    script(job, there, depth + 1, met)
                elif (n in stems or n in dropped) and not any(files.exists(d + "/" + n) for d in here):
                    lost(job, n + ".py", path, "", True)
            for f in dict.fromkeys(started):
                there = next((d + "/" + f for d in here if files.exists(d + "/" + f)), None)
                script(job, there, depth + 1, met) if there else lost(job, f, path, "")

    for j in jobs() if start is None else start:
        met = set()
        for f in j.get("files") or []:
            script(j["n"], f, 1, met) if files.exists(f) else lost(j["n"], f, "", f)
        for a in j.get("a") or []:
            w = str(a.get("w") or "").strip('" ').replace("\\", "/") or None
            x = str(a.get("x") or "").strip()
            line = ('"%s" ' % x.strip('"') if x else "") + str(a.get("g") or "")
            follow(j["n"], _Script(w, w).command(line), "", w, 0, met)
    return out


def after_update(tag, app=None, start=None, music=None, git=None):
    """What the jobs here would miss after an update to `tag` and have now. The tag must be fetched."""
    start = jobs() if start is None else start
    if not start:
        return []
    key = lambda r: (r["job"], r["file"], r["script"])  # noqa: E731
    now = {key(r) for r in find(start, Disk(app), music)}
    return [r for r in find(start, After(tag, app, git), music) if key(r) not in now]


# ------------------------------------------------------------------------------------------------ the words
def instead(r):
    """What to write instead of the lost name, or ""."""
    if not r["use"]:
        return ""
    if r["import"]:
        pkg, _dot, last = r["use"].rpartition(".")
        stem = r["file"][:-3]
        return "from %s import %s%s" % (pkg, last, "" if last == stem else " as " + stem)
    return "python -m " + r["use"]


def words(rows, most=3):
    """One sentence for each lost file. File and job names only, no folders: alerts go through a push service."""
    out = []
    for r in rows[:most]:
        use = instead(r)
        out.append("%s needs %s%s%s." % (r["job"], r["file"], " (named in %s)" % r["in"] if r["in"] else "",
                                         ": use \"%s\" instead" % use if use else ""))
    if len(rows) > most:
        out.append("And %d more." % (len(rows) - most))
    return " ".join(out)


def sig(rows):
    return ",".join(sorted({"%s>%s" % (r["job"], r["file"]) for r in rows}))


def health_row(tasks=None):
    """The health check, or None when nothing is missing."""
    rows = find(jobs(tasks))
    if not rows:
        return None
    one = len({r["job"] for r in rows}) == 1
    return {"key": "feed:lost-files", "name": "missing job files", "level": "warn", "sig": sig(rows),
            "text": "%s on this computer %s a file that is gone. A job can fail this way and still report success. %s docs/HEALTH.md "
                    "says what to do (\"A job that needs a file that is gone\")." % (
                        "A scheduled job" if one else "Scheduled jobs", "needs" if one else "need", words(rows))}


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        rows = after_update(args[0]) if args else find()
    except Exception as e:
        print("could not look: %s" % (str(e) or type(e).__name__))
        return 2
    for r in rows:
        print("%s: %s is gone%s%s" % (r["job"], r["path"], ", named in " + r["script"] if r["script"] else "", "\n    use: " + instead(r) if r["use"] else ""))
    print("%d missing file%s." % (len(rows), "" if len(rows) == 1 else "s"))
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
