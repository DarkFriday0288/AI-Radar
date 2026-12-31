import test from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { PassThrough } from "node:stream";
import { syncBuiltinESMExports } from "node:module";
import { basename, dirname, join } from "node:path";
import fs from "node:fs";
import childProcess from "node:child_process";
import { root, progress, collect, running, boards } from "./radar.mjs";

test("manual refresh starts once, shows progress, retains the old snapshot until the process exits", t => {
  const date = "2026-01-04T05:00:00Z";
  const next = "2026-01-04T11:00:00Z";
  let asOf = date;
  const oldRead = fs.readFileSync, oldStat = fs.statSync;
  const isData = file => typeof file === "string" && dirname(file) === join(root,"data");
  const child = new EventEmitter();
  child.stdout = new PassThrough();
  const original = process.env.RADAR_PY;
  const python = join(root, 'test interpreter', 'python.exe');
  process.env.RADAR_PY = python;
  t.after(() => {
    if (original === undefined) delete process.env.RADAR_PY;
    else process.env.RADAR_PY = original;
  });
  const spawn = t.mock.method(childProcess, "spawn", (exe,args,options) => {
    assert.equal(exe,python);
    assert.equal(options.shell,false);
    assert.ok(fs.existsSync(join(root, args[3])), "Python entry point must ship with the website");
    assert.equal(options.cwd,root);
    assert.equal(options.windowsHide,true);
    return child;
  });
  t.mock.method(fs, "statSync", (file,...args) =>
    isData(file) ? {mtimeMs:Date.parse(asOf)} : oldStat(file,...args));
  t.mock.method(fs, "readFileSync", (file,...args) => {
    if (!isData(file)) return oldRead(file,...args);
    return basename(file)==="items.json" ? "[]" : JSON.stringify({asOf});
  });
  syncBuiltinESMExports();
  t.after(()=>{t.mock.restoreAll();syncBuiltinESMExports();});
  assert.equal(progress().asOf,date);
  assert.equal(spawn.mock.callCount(),0);
  assert.equal(collect().state,"running");
  assert.deepEqual(spawn.mock.calls[0].arguments[1],["-X","utf8","-B","src/radar.py","--progress","--chinese"]);
  child.stdout.write("RADAR sources 4 29\n");
  assert.equal(collect().at,4);
  assert.equal(spawn.mock.callCount(),1);
  asOf = next;
  assert.equal(progress().asOf,date);
  child.emit("close",0);
  assert.equal(running(),false);
  assert.equal(progress().state,"done");
  assert.equal(progress().asOf,next);
  collect();
  child.emit("close",1);
  assert.equal(progress().state,"error");
  assert.equal(progress().asOf,next);
  child.stdout.end();
  child.stdout = new PassThrough();
  assert.equal(collect(true).stage,"translate");
  assert.deepEqual(spawn.mock.calls[2].arguments[1],["-X","utf8","-B","src/chinese_reader.py","--progress"]);
  child.stdout.write("TRANSLATED 3\n");
  child.emit("close",0);
  assert.equal(progress().state,"done");
  assert.equal(progress().made,3);
  child.stdout.end();
});

test("GitHub boards keep distinct period lists, strip private fields and reject foreign hosts", () => {
  const row = {url:"https://github.com/owner/name",total:120,added:36,privateNotes:"secret"};
  const result = boards({github:{weeks:[{rows:[row,{url:"https://github.com.example.com/owner/name"}]}],
    overall:{rows:[{...row,total:2000}]}}});
  assert.deepEqual(result.map(r=>r.id),["weekly","overall","daily","monthly"]);
  assert.equal(result[0].rows.length,1);
  assert.equal(result[1].rows[0].total,2000);
  assert.doesNotMatch(JSON.stringify(result),/privateNotes|secret/);
});
