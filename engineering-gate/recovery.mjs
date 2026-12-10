// Pure routing decision. No write, merge, deployment, or credential authority.
export function nextAction(s) {
 if(!s || !Number.isInteger(s.attempts) || s.attempts<0) return "hold-invalid";
 if(s.protected || s.scopeChanged || s.securityRisk || s.uncertainWrite) return "escalate";
 if(!s.currentEvidence) return "refresh-and-reverify";
 if(s.status==="success") return "independent-review";
 if(s.status==="pending") return "check-status";
 if(s.status!=="failure") return "hold-invalid";
 if(s.attempts>=2 || s.repairable!==true) return "escalate";
 return "diagnose-fix-reverify";
}
