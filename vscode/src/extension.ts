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
import { decisionLink } from "./core/link";
import { pathInProject } from "./core/match";
import { SERVER_NAME } from "./core/mcp";
import { addServer, preview, type ServerEntry } from "./core/mcpConfig";
import { groupForFile, sortDecisions } from "./core/sort";
import { decisionText, oneLine } from "./core/text";

const TEXT_SCHEME = "buildberry-decision";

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

  project(folder: string): Project | undefined {
    return this.projects.find((p) => p.folder.uri.toString() === folder);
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
    item.command = { command: "buildberry.open", title: "Open Decision", arguments: [node] };
    return item;
  }
}

type OpenFile = { folder: vscode.WorkspaceFolder; path: string };

/**
 * The file in the active editor tab, as a path from the top of its project folder.
 * While a decision's text is the active tab, this stays the project file that was open before it.
 */
let lastOpen: OpenFile | undefined;

function openFile(): OpenFile | undefined {
  const input = vscode.window.tabGroups.activeTabGroup.activeTab?.input;
  let uri: vscode.Uri | undefined;
  if (input instanceof vscode.TabInputText || input instanceof vscode.TabInputCustom) uri = input.uri;
  else if (input instanceof vscode.TabInputTextDiff) uri = input.modified;
  else uri = vscode.window.activeTextEditor?.document.uri;
  if (uri?.scheme === TEXT_SCHEME) return lastOpen;
  lastOpen = fileInProject(uri);
  return lastOpen;
}

function fileInProject(uri: vscode.Uri | undefined): OpenFile | undefined {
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

/** Where the text of a decision opens: a read-only plain-text document. */
function textUri(project: Project, decision: SharedDecision): vscode.Uri {
  return vscode.Uri.from({ scheme: TEXT_SCHEME, path: `/${decision.id}`, query: project.folder.uri.toString() });
}

class DecisionTexts implements vscode.TextDocumentContentProvider {
  private readonly changed = new vscode.EventEmitter<vscode.Uri>();
  readonly onDidChange = this.changed.event;

  constructor(private readonly decisions: Decisions) {}

  provideTextDocumentContent(uri: vscode.Uri): string {
    const project = this.decisions.project(uri.query);
    const decision = project?.decisions.find((d) => `/${d.id}` === uri.path);
    if (!project || !decision) return "This decision is no longer in the project.\n";
    return decisionText(decision, project.decisions);
  }

  refreshOpen(): void {
    for (const doc of vscode.workspace.textDocuments) {
      if (doc.uri.scheme === TEXT_SCHEME) this.changed.fire(doc.uri);
    }
  }
}

async function showText(node: Node | undefined): Promise<void> {
  if (node?.kind !== "decision") return;
  const doc = await vscode.workspace.openTextDocument(textUri(node.project, node.decision));
  await vscode.languages.setTextDocumentLanguage(doc, "plaintext");
  await vscode.window.showTextDocument(doc, { preview: true });
}

async function open(node: Node | undefined): Promise<void> {
  if (node?.kind !== "decision") return;
  const address = vscode.workspace.getConfiguration("buildberry").get<string>("siteAddress", "").trim();
  if (address === "") return showText(node);
  const link = decisionLink(address, node.decision.id);
  if (link === null) {
    void vscode.window.showWarningMessage(
      "The site address in settings isn't a web address, so the decision opens here.",
    );
    return showText(node);
  }
  await vscode.env.openExternal(vscode.Uri.parse(link, true));
}

/**
 * Keeps a copy of the decision server where its path stays the same when the extension is updated,
 * so a project's `.mcp.json` keeps working.
 */
async function placeServer(context: vscode.ExtensionContext): Promise<vscode.Uri> {
  const target = vscode.Uri.joinPath(context.globalStorageUri, "mcp.js");
  await vscode.workspace.fs.createDirectory(context.globalStorageUri);
  await vscode.workspace.fs.copy(vscode.Uri.joinPath(context.extensionUri, "dist", "mcp.js"), target, {
    overwrite: true,
  });
  return target;
}

async function readText(uri: vscode.Uri): Promise<string | null> {
  try {
    return new TextDecoder().decode(await vscode.workspace.fs.readFile(uri));
  } catch {
    return null;
  }
}

async function addMcpServer(context: vscode.ExtensionContext): Promise<void> {
  const folders = vscode.workspace.workspaceFolders ?? [];
  const folder =
    folders.length > 1
      ? await vscode.window.showWorkspaceFolderPick({ placeHolder: "Which project should coding agents read?" })
      : folders[0];
  if (!folder) {
    if (folders.length === 0) void vscode.window.showInformationMessage("Open a project folder first.");
    return;
  }
  const file = vscode.Uri.joinPath(folder.uri, ".mcp.json");
  const server = vscode.Uri.joinPath(context.globalStorageUri, "mcp.js");
  const entry: ServerEntry = { command: "node", args: [server.fsPath] };
  const first = addServer(await readText(file), SERVER_NAME, entry);
  if (first.kind === "already") {
    await placeServer(context);
    void vscode.window.showInformationMessage(`.mcp.json already has the decision server "${SERVER_NAME}".`);
    return;
  }
  if (first.kind === "taken") {
    void vscode.window.showWarningMessage(
      `.mcp.json already has a server named "${SERVER_NAME}" that is set up differently. Nothing was changed.`,
    );
    return;
  }
  if (first.kind === "broken") {
    void vscode.window.showErrorMessage(`.mcp.json wasn't changed, because ${first.reason}.`);
    return;
  }
  const choice = await vscode.window.showInformationMessage(
    "Add the decision server to .mcp.json?",
    {
      modal: true,
      detail:
        `Coding agents that read ${vscode.workspace.asRelativePath(file, true)} will be able to search and read ` +
        `this project's decisions. This goes into "mcpServers":\n\n${preview(SERVER_NAME, entry)}\n\n` +
        "The path works only on this computer, so leave this entry out if your team commits .mcp.json.",
    },
    "Add",
  );
  if (choice !== "Add") return;
  await placeServer(context);
  // Read again, in case the file changed while the question was open.
  const result = addServer(await readText(file), SERVER_NAME, entry);
  if (result.kind !== "added") {
    void vscode.window.showWarningMessage(".mcp.json changed in the meantime. Nothing was changed; try again.");
    return;
  }
  await vscode.workspace.fs.writeFile(file, new TextEncoder().encode(result.text));
  void vscode.window.showInformationMessage(`Added "${SERVER_NAME}" to .mcp.json.`);
}

export function activate(context: vscode.ExtensionContext): void {
  const decisions = new Decisions();
  const texts = new DecisionTexts(decisions);
  const view = vscode.window.createTreeView("buildberry.decisions", { treeDataProvider: decisions });
  view.title = "Decisions";

  let timer: ReturnType<typeof setTimeout> | undefined;
  const reloadSoon = () => {
    clearTimeout(timer);
    timer = setTimeout(() => void decisions.reload().then(() => texts.refreshOpen()), 100);
  };
  const watcher = vscode.workspace.createFileSystemWatcher("**/{.buildberry,.buildberry/**}");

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
    vscode.workspace.registerTextDocumentContentProvider(TEXT_SCHEME, texts),
    vscode.commands.registerCommand("buildberry.refresh", () => decisions.reload().then(() => texts.refreshOpen())),
    vscode.commands.registerCommand("buildberry.open", open),
    vscode.commands.registerCommand("buildberry.showText", showText),
    vscode.commands.registerCommand("buildberry.addMcpServer", () => addMcpServer(context)),
    { dispose: () => clearTimeout(timer) },
  );
  void decisions.reload();
  // Refresh the copy of the server after an update, but only where it was set up before.
  void vscode.workspace.fs.stat(vscode.Uri.joinPath(context.globalStorageUri, "mcp.js")).then(
    () => placeServer(context),
    () => undefined,
  );
}

export function deactivate(): void {}
