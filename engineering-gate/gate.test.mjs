import {test} from "node:test";
import assert from "node:assert/strict";
import {ESLint} from "eslint";
import {assess} from "./size.mjs";
const lint=new ESLint();
test("size boundaries",()=>{
 for(const n of [799,800,1000,1001])assert.deepEqual(assess("x\n".repeat(n)),{lines:n,warning:n>=800,blocked:n>1000});
 assert.equal(assess("x\n".repeat(1100),1100).blocked,false);
 assert.equal(assess("x\n".repeat(1101),1100).blocked,true);
});
test("clean",async()=>{const [r]=await lint.lintText("export const x:number=1;",{filePath:"x.ts"});assert.equal(r.errorCount,0)});
for(const [rule,source,file,severity] of [
 ["@typescript-eslint/no-explicit-any","export const x:any=1;","x.ts",2],
 ["@typescript-eslint/ban-ts-comment","// @ts-ignore\nexport const x=1;","x.ts",2],
 ["@typescript-eslint/no-unused-vars","import {readFile} from 'node:fs'; export const x=1;","x.ts",2],
 ["no-empty","try {throw Error()} catch {}","x.ts",2],
 ["no-debugger","debugger;","x.ts",2],
 ["jsx-a11y/alt-text","export const View=()=> <img src='a.png'/>;","x.tsx",2],
 ["react-hooks/rules-of-hooks","import {useState} from 'react'; export function View({ok}:{ok:boolean}){if(ok){useState(0)}return null;}","x.tsx",2],
 ["max-lines","// line\n".repeat(1001),"x.ts",2],
 ["max-depth","export function f(x:boolean){if(x){if(x){if(x){if(x){return 1}}}}return 0}","x.ts",1],
 ["max-lines-per-function","export function f(){\n"+"// line\n".repeat(100)+"return 1;\n}","x.ts",1]
])test(rule,async()=>{const [r]=await lint.lintText(source,{filePath:file});assert.ok(r.messages.some(m=>m.ruleId===rule&&m.severity===severity),JSON.stringify(r.messages))});
