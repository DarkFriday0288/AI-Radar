import test from "node:test";
import assert from "node:assert/strict";
import {chineseCopy} from "./chinese.mjs";
import {feedApi,makeFeed} from "./feed.mjs";

test("plain Chinese articles, traditional characters and translation provenance",()=>{
  const item={title:"軟體開發工具推出新版本",desc:"這套開發工具更新了使用介面。"};
  const zh=chineseCopy(item);
  assert.match(zh.title,/软件开发/);
  assert.equal(zh.originalTitle,item.title);
  assert.equal(zh.machine,false);
  const row={uid:"test",title:"A test article",url:"https://example.com/test",time:"2026-12-12T00:00:00Z",desc:"Source for testing"};
  const edited={sourceTitle:row.title,title:"示例文章标题",summary:"这里有详细资料。"};
  const view=feedApi("/items/test",new URLSearchParams(),makeFeed([row],{}, {test:edited}));
  assert.equal(view.originalExcerpt,row.desc);
  assert.equal(view.machine,true);
  assert.equal(chineseCopy(row,{...edited,edited:true}).machine,false);
  assert.notEqual(chineseCopy({...row,title:"Another article"},edited).title,edited.title);
});
test("preserve GitHub identifier and translate description",()=>{
  const row={title:"owner/tool",url:"https://github.com/owner/tool",desc:"A developer utility."};
  const c=chineseCopy(row,{summary:"owner/tool 是一个处理文本文件的开源工具。"});
  assert.equal(c.title,row.title);
  assert.equal(c.summary,"处理文本文件的开源工具。");
});
