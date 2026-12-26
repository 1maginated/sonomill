import json, os, re, subprocess, sys, time, multiprocessing as mp
sys.path.insert(0, "scratch")
from lib import *
ADMIN = ["#/", "#/listening"] + ["#/library/" + x for x in "tagging review health recognise talk follow playlist tags covers names".split()] + \
  ["#/system/" + x for x in "health machines navidrome jobs backups logs ask".split()] + ["#/listeners/" + x for x in "people requests add collections".split()] + ["#/settings"] + \
  ["#/settings/menu/" + x for x in "sources people connections library covers lyrics mixes notifications appearance security storage ai system navidrome services".split()] + \
  ["#/settings/" + x for x in "setup sources config server covers worker schedule storage lyrics library mixes listeningtest people security alerts keys updates startup navidrome models access modules".split()] + ["#/nothing", "#/settings/nothing"]
def crawl(name, w, dark, who):
    with sync_playwright() as p:
        x = Walk(p, name, w, 780 if w < 500 else 900, dark)
        try:
            x.login("boss", "made-up-pass-1"); x.snap("after sign-in")
            for h in ADMIN:
                try:
                    x.p.goto(BASE + "admin/" + h); x.settle(1.0); x.snap(h)
                except Exception as e: x.say("!! CRAWL", h, repr(e)[:300])
        finally: x.b.close()
if __name__ == "__main__":
    print("== first look, nothing set up")
    ps = [mp.Process(target=crawl, args=a) for a in (("empty-pc-light", 1280, False, ""), ("empty-phone-dark", 375, True, ""))]
    [q.start() for q in ps]; [q.join() for q in ps]
