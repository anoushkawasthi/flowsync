// The parts that need VS Code: the list in the sidebar, watching files and the commands.
import * as vscode from "vscode";
import {
  DECISIONS_FOLDER,
  type DecisionFile,
  type Problem,
  readDecisions,
  type SharedDecision,
  statusWords,
} from "./core/decisions";
import { pathInProject } from "./core/match";
import { groupForFile, sortDecisions } from "./core/sort";
import { oneLine } from "./core/text";

interface Project {
  folder: vscode.WorkspaceFolder;
  decisions: SharedDecision[];
  problems: Problem[];
}

type Node =
  | { kind: "group"; id: string; label: string; count: number; children: Node[] }
  | { kind: "decision"; project: Project; decision: SharedDecision }
  | { kind: "line"; id: string; text: string; icon: string };

const STATUS_ICONS: Record<SharedDecision["status"], string> = {
  final: "pass",
  needs_another_look: "warning",
  idea: "lightbulb",
  replaced: "history",
  withdrawn: "circle-slash",
};

class Decisions implements vscode.TreeDataProvider<Node> {
  private projects: Project[] = [];
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;

  async reload(): Promise<void> {
    const folders = vscode.workspace.workspaceFolders ?? [];
    this.projects = await Promise.all(folders.map(readProject));
    this.changed.fire();
  }

  redraw(): void {
    this.changed.fire();
  }

  find(folder: vscode.WorkspaceFolder, id: string): SharedDecision | undefined {
    return this.projects
      .find((p) => p.folder.uri.toString() === folder.uri.toString())
      ?.decisions.find((d) => d.id === id);
  }

  getChildren(node?: Node): Node[] {
    if (node) return node.kind === "group" ? node.children : [];
    const problems: Node[] = this.projects.flatMap((p) =>
      p.problems.map((problem) => ({
        kind: "line" as const,
        id: `problem:${p.folder.uri}:${problem.file}`,
        text: problem.message,
        icon: "warning",
      })),
    );
    const all = this.projects.flatMap((project) => project.decisions.map((decision) => ({ project, decision })));
    if (all.length === 0) return problems;

    const open = openFile();
    const project = open && this.projects.find((p) => p.folder.uri.toString() === open.folder.uri.toString());
    if (!open || !project) {
      return [...problems, ...this.sorted(all)];
    }
    const { forFile } = groupForFile(project.decisions, open.path);
    const covering = new Set(forFile);
    const others = all.filter((item) => !covering.has(item.decision));
    const name = open.path.split("/").pop() ?? open.path;
    const forFileNodes: Node[] =
      forFile.length > 0
        ? forFile.map((decision) => ({ kind: "decision", project, decision }))
        : [{ kind: "line", id: "none-for-file", text: "No decisions cover this file.", icon: "info" }];
    return [
      ...problems,
      { kind: "group", id: "group:file", label: `For ${name}`, count: forFile.length, children: forFileNodes },
      {
        kind: "group",
        id: "group:others",
        label: "Other decisions",
        count: others.length,
        children: this.sorted(others),
      },
    ];
  }

  private sorted(items: { project: Project; decision: SharedDecision }[]): Node[] {
    const order = new Map(sortDecisions(items.map((i) => i.decision)).map((d, i) => [d, i]));
    return [...items]
      .sort((a, b) => (order.get(a.decision) ?? 0) - (order.get(b.decision) ?? 0))
      .map(({ project, decision }) => ({ kind: "decision", project, decision }));
  }

  getTreeItem(node: Node): vscode.TreeItem {
    if (node.kind === "group") {
      const item = new vscode.TreeItem(node.label, vscode.TreeItemCollapsibleState.Expanded);
      item.id = node.id;
      item.description = String(node.count);
      item.accessibilityInformation = { label: `${node.label}, ${node.count}` };
      return item;
    }
    if (node.kind === "line") {
      const item = new vscode.TreeItem(oneLine(node.text));
      item.id = node.id;
      item.iconPath = new vscode.ThemeIcon(node.icon);
      item.tooltip = oneLine(node.text);
      return item;
    }
    const { decision, project } = node;
    const title = oneLine(decision.title);
    const status = statusWords(decision.status);
    const replacedBy = decision.replaced_by ? project.decisions.find((d) => d.id === decision.replaced_by) : undefined;
    const item = new vscode.TreeItem(title);
    item.id = `decision:${project.folder.uri}:${decision.id}`;
    item.description = status;
    item.iconPath = new vscode.ThemeIcon(STATUS_ICONS[decision.status]);
    item.contextValue = "decision";
    item.tooltip = [
      title,
      oneLine(decision.choice),
      replacedBy ? `Replaced by: ${oneLine(replacedBy.title)}` : `Status: ${status}`,
    ].join("\n");
    item.accessibilityInformation = { label: `${title}, ${status}` };
    return item;
  }
}

/** The file in the active editor tab, as a path from the top of its project folder. */
function openFile(): { folder: vscode.WorkspaceFolder; path: string } | undefined {
  const input = vscode.window.tabGroups.activeTabGroup.activeTab?.input;
  let uri: vscode.Uri | undefined;
  if (input instanceof vscode.TabInputText || input instanceof vscode.TabInputCustom) uri = input.uri;
  else if (input instanceof vscode.TabInputTextDiff) uri = input.modified;
  else uri = vscode.window.activeTextEditor?.document.uri;
  if (uri?.scheme !== "file") return undefined;
  const folder = vscode.workspace.getWorkspaceFolder(uri);
  if (!folder) return undefined;
  const path = pathInProject(folder.uri.fsPath, uri.fsPath);
  return path === null ? undefined : { folder, path };
}

async function readProject(folder: vscode.WorkspaceFolder): Promise<Project> {
  const dir = vscode.Uri.joinPath(folder.uri, DECISIONS_FOLDER);
  let entries: [string, vscode.FileType][] = [];
  try {
    entries = await vscode.workspace.fs.readDirectory(dir);
  } catch {
    return { folder, decisions: [], problems: [] };
  }
  const names = entries.filter(([n, type]) => type === vscode.FileType.File && n.endsWith(".json")).map(([n]) => n);
  const files: DecisionFile[] = [];
  const problems: Problem[] = [];
  for (const name of names) {
    try {
      const bytes = await vscode.workspace.fs.readFile(vscode.Uri.joinPath(dir, name));
      files.push({ name, text: new TextDecoder().decode(bytes) });
    } catch {
      problems.push({ file: name, message: `${name} was skipped: it couldn't be read.` });
    }
  }
  const result = readDecisions(files);
  return { folder, decisions: result.decisions, problems: [...problems, ...result.problems] };
}

export function activate(context: vscode.ExtensionContext): void {
  const decisions = new Decisions();
  const view = vscode.window.createTreeView("buildberry.decisions", { treeDataProvider: decisions });
  view.title = "Decisions";

  let timer: ReturnType<typeof setTimeout> | undefined;
  const reloadSoon = () => {
    clearTimeout(timer);
    timer = setTimeout(() => void decisions.reload(), 100);
  };
  const watcher = vscode.workspace.createFileSystemWatcher(`**/${DECISIONS_FOLDER}/**`);

  context.subscriptions.push(
    view,
    watcher,
    watcher.onDidCreate(reloadSoon),
    watcher.onDidChange(reloadSoon),
    watcher.onDidDelete(reloadSoon),
    vscode.workspace.onDidChangeWorkspaceFolders(reloadSoon),
    vscode.window.onDidChangeActiveTextEditor(() => decisions.redraw()),
    vscode.window.tabGroups.onDidChangeTabs(() => decisions.redraw()),
    vscode.window.tabGroups.onDidChangeTabGroups(() => decisions.redraw()),
    vscode.commands.registerCommand("buildberry.refresh", () => decisions.reload()),
    { dispose: () => clearTimeout(timer) },
  );
  void decisions.reload();
}

export function deactivate(): void {}
