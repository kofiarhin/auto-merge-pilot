export function assess(text, legacy=1000){
 if(!Number.isSafeInteger(legacy)||legacy<1000)throw Error("Invalid baseline");
 const lines=text===""?0:text.split(/\r\n|\r|\n/).length-(/[\r\n]$/.test(text)?1:0);
 return {lines,warning:lines>=800,blocked:lines>legacy};
}
