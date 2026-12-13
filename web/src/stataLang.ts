// Stata for Monaco (the Code view, Code.tsx): Monaco has no Stata of its own. A small Monarch grammar,
// enough to read a do-file at a glance: the three kinds of comment, strings (compound `"..."' too),
// local `name' and global $name macros, numbers and missing values, and the commands a study uses.
// It colours; it does not check. Registered once, when Monaco first loads.
import type * as Monaco from "monaco-editor/editor/editor.api";

/** The commands and prefixes coloured as keywords (Stata accepts their abbreviations; the common ones are listed). */
const COMMANDS = [
  // data in and out
  "use", "save", "import", "export", "delimited", "excel", "insheet", "outsheet", "clear", "set", "preserve", "restore",
  "merge", "append", "joinby", "reshape", "collapse", "contract", "expand", "fillin", "cross",
  // variables
  "generate", "gen", "g", "replace", "egen", "drop", "keep", "rename", "ren", "order", "sort", "gsort", "recode",
  "label", "lab", "variable", "var", "define", "values", "encode", "decode", "destring", "tostring", "format", "compress",
  "duplicates", "isid", "xtile", "pctile", "tempvar", "tempname", "tempfile",
  // looking
  "describe", "des", "codebook", "summarize", "summarise", "sum", "su", "tabulate", "tab", "tabstat", "table", "list", "li",
  "count", "inspect", "display", "di", "correlate", "corr", "pwcorr", "histogram", "graph", "twoway", "scatter", "line",
  // estimation and after
  "regress", "reg", "areg", "reghdfe", "xtreg", "ivregress", "ivreg2", "logit", "logistic", "probit", "poisson", "nbreg",
  "ppmlhdfe", "tobit", "qreg", "mixed", "xtset", "tsset", "predict", "margins", "marginsplot", "test", "testparm", "lincom",
  "nlcom", "estimates", "est", "eststo", "esttab", "estout", "outreg2", "vce", "robust", "cluster", "absorb",
  // programming
  "if", "else", "in", "by", "bysort", "bys", "foreach", "forvalues", "forval", "while", "continue", "local", "global",
  "scalar", "matrix", "mat", "mata", "program", "end", "syntax", "args", "version", "capture", "cap", "quietly", "qui",
  "noisily", "noi", "assert", "confirm", "exit", "return", "ereturn", "sreturn", "do", "run", "include", "log", "cd",
  "of", "varlist", "numlist", "newlist",
];

/** The grammar: Monarch states for code, block comments (they nest in Stata), the two kinds of string, and local macros. */
export const stataLanguage: Monaco.languages.IMonarchLanguage = {
  defaultToken: "",
  tokenPostfix: ".stata",
  keywords: COMMANDS,
  tokenizer: {
    root: [
      // "*" comments a whole line only when it is the line's first character (after spaces); elsewhere it multiplies.
      [/^\s*\*.*$/, "comment"],
      [/\/\/.*$/, "comment"], // "//" and the "///" line continuation
      [/\/\*/, "comment", "@comment"],
      [/`"/, "string", "@compound"],
      [/"/, "string", "@string"],
      [/`/, "variable", "@local"],
      [/\$\{?[A-Za-z_]\w*\}?/, "variable"],
      [/[A-Za-z_]\w*/, { cases: { "@keywords": "keyword", "@default": "identifier" } }],
      [/(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?/, "number"],
      [/\.[a-z]?(?!\w)/, "number"], // missing values: . and .a to .z
      [/[{}()[\]]/, "@brackets"],
      [/[=<>!~&|+\-*/^#]+/, "operator"],
      [/[,:;]/, "delimiter"],
    ],
    comment: [
      [/[^/*]+/, "comment"],
      [/\/\*/, "comment", "@push"],
      [/\*\//, "comment", "@pop"],
      [/[/*]/, "comment"],
    ],
    string: [
      [/[^"`$]+/, "string"],
      [/`/, "variable", "@local"],
      [/\$\{?[A-Za-z_]\w*\}?/, "variable"],
      [/"/, "string", "@pop"],
      [/\$/, "string"],
    ],
    // `"..."' may hold plain double quotes and nest.
    compound: [
      [/[^"`$']+/, "string"],
      [/`"/, "string", "@push"],
      [/"'/, "string", "@pop"],
      [/`/, "variable", "@local"],
      [/\$\{?[A-Za-z_]\w*\}?/, "variable"],
      [/["'$]/, "string"],
    ],
    // `name', which may nest: `x`i''.
    local: [
      [/[^`']+/, "variable"],
      [/`/, "variable", "@push"],
      [/'/, "variable", "@pop"],
    ],
  },
};

/** Brackets, comments and auto-closing pairs for Stata (a local macro closes ` with '). */
const stataConfig: Monaco.languages.LanguageConfiguration = {
  comments: { lineComment: "//", blockComment: ["/*", "*/"] },
  brackets: [["{", "}"], ["[", "]"], ["(", ")"]],
  autoClosingPairs: [
    { open: "{", close: "}" }, { open: "[", close: "]" }, { open: "(", close: ")" },
    { open: '"', close: '"', notIn: ["string"] }, { open: "`", close: "'", notIn: ["string", "comment"] },
  ],
  surroundingPairs: [{ open: "(", close: ")" }, { open: '"', close: '"' }, { open: "`", close: "'" }],
};

/** Register Stata with a loaded Monaco: .do and .ado files open as "stata". */
export function registerStata(monaco: typeof Monaco): void {
  monaco.languages.register({ id: "stata", extensions: [".do", ".ado"], aliases: ["Stata"] });
  monaco.languages.setMonarchTokensProvider("stata", stataLanguage);
  monaco.languages.setLanguageConfiguration("stata", stataConfig);
}
