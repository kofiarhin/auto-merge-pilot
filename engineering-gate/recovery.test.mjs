import {test} from "node:test";
import assert from "node:assert/strict";
import {nextAction} from "./recovery.mjs";
const failure={status:"failure",attempts:0,currentEvidence:true,repairable:true};
test("two bounded routine repairs",()=>{
 assert.equal(nextAction(failure),"diagnose-fix-reverify");
 assert.equal(nextAction({...failure,attempts:1}),"diagnose-fix-reverify");
 assert.equal(nextAction({...failure,attempts:2}),"escalate");
});
test("green continues to independent review",()=>assert.equal(nextAction({...failure,status:"success"}),"independent-review"));
test("pending checks are not failures",()=>assert.equal(nextAction({...failure,status:"pending"}),"check-status"));
test("stale evidence refreshed",()=>assert.equal(nextAction({...failure,currentEvidence:false}),"refresh-and-reverify"));
for(const key of ["protected","scopeChanged","securityRisk","uncertainWrite"])test("stop "+key,()=>assert.equal(nextAction({...failure,[key]:true}),"escalate"));
test("unrepairable escalates",()=>assert.equal(nextAction({...failure,repairable:false}),"escalate"));
test("invalid fails closed",()=>assert.equal(nextAction({...failure,attempts:-1}),"hold-invalid"));
