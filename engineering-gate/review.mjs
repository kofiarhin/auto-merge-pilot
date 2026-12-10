// Advisory synthetic checks; not a general-purpose security scanner.
import ts from "typescript";
export function inspect(sources) {
 const findings=[], occurrences=new Map();
 for(const [path,text] of Object.entries(sources)){
  if(/(?:-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\b(?:ghp_|github_pat_|AKIA)[A-Za-z0-9_]{16,}\b|\b(?:api[_-]?key|password|secret|token)\s*[:=]\s*["'][^"'\n]{12,}["'])/i.test(text)) findings.push({path,rule:"possible-secret"});
  if(!/\.tsx?$/.test(path))continue;
  const tree=ts.createSourceFile(path,text,ts.ScriptTarget.Latest,true,path.endsWith(".tsx")?ts.ScriptKind.TSX:ts.ScriptKind.TS);
  function visit(n){
   if(ts.isFunctionLike(n)&&n.body&&ts.isBlock(n.body)){
    const tokens=n.body.getText(tree).replace(/\s+/g," ").trim();
    if(n.body.statements.length>=3&&tokens.length>=80){const a=occurrences.get(tokens)||[];a.push(path);occurrences.set(tokens,a)}
    const count=tree.getLineAndCharacterOfPosition(n.end).line-tree.getLineAndCharacterOfPosition(n.getStart(tree)).line+1;
    const name=n.name?.getText(tree)|| (ts.isVariableDeclaration(n.parent)?n.parent.name.getText(tree):"");
    if(/^[A-Z]/.test(name)&&count>=300)findings.push({path,rule:"component-size-review"});
   }
   if(ts.isAsExpression(n)||ts.isTypeAssertionExpression(n))findings.push({path,rule:"assertion-review"});
   if(ts.isImportDeclaration(n)&&path.includes("/components/")&&/(?:\/api\/|\/repositories\/|mongoose)/.test(n.moduleSpecifier.getText(tree)))findings.push({path,rule:"ui-boundary-review"});
   ts.forEachChild(n,visit);
  }
  visit(tree);
 }
 for(const paths of occurrences.values())if(paths.length>=3)findings.push({paths,rule:"duplication-review"});
 return findings;
}
export function decide(input,trusted){
 const reasons=[];
 const check=(ok,reason)=>{if(!ok)reasons.push(reason)};
 const sha=x=>typeof x==="string"&&/^[a-f0-9]{40}$/.test(x);
 const keys=["repository","pr","head","base","policyRevision"];
 const bound=x=>x&&keys.every(k=>x[k]===trusted[k]);
 check(trusted.repository==="kofiarhin/auto-merge-pilot"&&Number.isSafeInteger(trusted.pr)&&trusted.pr>0&&sha(trusted.head)&&sha(trusted.base)&&sha(trusted.policyRevision)&&bound(input),"identity");
 check(Array.isArray(input.paths)&&input.paths.length>0&&input.paths.every(p=>p==="fixture.txt"),"scope or protected path");
 const required=["Verify synthetic fixture","Sandbox lint","Sandbox coverage","Sandbox Docker build and smoke","Verify engineering rules","Verify advisory review"];
 const checks=input.checks;
 check(Array.isArray(checks)&&checks.length===required.length&&required.every(name=>checks.filter(c=>c.name===name&&bound(c)&&c.appId===15368&&c.conclusion==="success").length===1),"required CI");
 check(bound(input.protection)&&input.protection.active===true&&input.protection.noBypass===true&&input.protection.strict===true&&Array.isArray(input.protection.required)&&input.protection.required.length===required.length&&required.every(n=>input.protection.required.includes(n)),"protection");
 check(bound(input.review)&&input.review.independent===true&&input.review.complete===true&&input.review.resolved===true&&Array.isArray(input.review.findings)&&input.review.findings.length===0,"review");
 check(Number.isInteger(input.risk)&&input.risk>=1&&input.risk<=8,"risk");
 return {decision:reasons.length?"hold":"eligible",reasons,merge:"not_attempted"};
}
