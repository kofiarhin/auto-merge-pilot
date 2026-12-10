import js from "@eslint/js";
import ts from "typescript-eslint";
import hooks from "eslint-plugin-react-hooks";
import a11y from "eslint-plugin-jsx-a11y";
export default ts.config(js.configs.recommended,...ts.configs.recommended,{
 files:["**/*.{ts,tsx}"],
 plugins:{"react-hooks":hooks,"jsx-a11y":a11y},
 rules:{...hooks.configs.recommended.rules,...a11y.configs.recommended.rules,
 "@typescript-eslint/no-explicit-any":"error",
 "@typescript-eslint/ban-ts-comment":["error",{"ts-ignore":true,"ts-nocheck":true,"ts-expect-error":"allow-with-description"}],
 "no-empty":"error","no-debugger":"error","no-console":"warn",
 "max-lines":["error",1000],"max-lines-per-function":["warn",100],"max-depth":["warn",3],"complexity":["warn",10]}
});
