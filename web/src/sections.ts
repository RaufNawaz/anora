// The rail's sections and their tabs: the one list the rail, the palette and the address (`view=`) read.
import { Bot, ChartColumn, ChartScatter, ClipboardList, CodeXml, Database, FileText, Settings, Sigma } from "lucide-react";
import type { RailSection } from "./Rail";

/** The rail's sections, top to bottom in the order of a study, AI and Settings apart at the foot (docs/SPEC_NAVIGATION.md).
 * Adding a section is one entry here and its sheet in App's `panels`. A tab's id is its address (`view=`). */
export const SECTIONS: Omit<RailSection, "panel" | "mark">[] = [
  {
    id: "data", label: "Data", icon: Database, width: "420px", hint: "the datasets, adding one, boundary years",
    tabs: [
      { id: "datasets", label: "Datasets", hint: "the project's datasets; browse their tables" },
      { id: "add", label: "Add data", hint: "a CSV or Stata file, or lines: roads, rivers, rail" },
      { id: "boundary", label: "Boundary years", hint: "old boundaries, a crosswalk, a table bridged" },
    ],
  },
  { id: "explore", label: "Explore", icon: ChartScatter, width: "720px", host: "cj", hint: "a distribution, or two variables against each other; no test" },
  { id: "plan", label: "Plan", icon: ClipboardList, width: "720px", host: "cj", hint: "the pre-registration plan: draft, seal, run, deviations report, export for OSF" },
  {
    id: "test", label: "Test", icon: Sigma, width: "720px", host: "cj", hint: "test a conjecture; its result, its curve, the analysis log",
    tabs: [
      { id: "test", label: "New test", hint: "write a conjecture and the sign you expect, then run it" },
      { id: "result", label: "Result", hint: "of the test shown, or the latest" },
      { id: "curve", label: "Specification curve", hint: "of the test shown, or the latest" },
      { id: "log", label: "Analysis log", hint: "every test run, in order" },
    ],
  },
  { id: "figures", label: "Figures", icon: ChartColumn, width: "720px", host: "cj", hint: "visualize: the tests' regression table and coefficient plot, a correlation table" },
  { id: "code", label: "Code", icon: CodeXml, width: "60vw", hint: "the project's files: edit, run, keep the variables a script makes" },
  {
    id: "paper", label: "Paper", icon: FileText, width: "720px", host: "cj", hint: "paper outputs and referee rounds",
    tabs: [
      { id: "paper", label: "Paper outputs", hint: "table, appendix, methods, numbers: LaTeX, Markdown, Word" },
      { id: "rounds", label: "Referee rounds", hint: "requests, the tests that answer them, the response table" },
    ],
  },
  { id: "ai", label: "AI", icon: Bot, width: "720px", foot: true, hint: "connect an AI: optional, with your own key" },
  { id: "settings", label: "Settings", icon: Settings, width: "560px", foot: true, hint: "theme, text size, layout, your own CSS" },
];

/** The section a tab (or a section's own id) belongs to. */
export const sectionOfTab = (tab: string) => SECTIONS.find((x) => x.id === tab || x.tabs?.some((t) => t.id === tab));


