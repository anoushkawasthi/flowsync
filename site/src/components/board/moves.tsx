// Plays what changed between two scenes of the board. React tells when the page is about to change, so things can be
// measured where they were, and again when it has.

import { Component, createRef, type ReactNode } from "react";
import * as motion from "@/lib/motion";
import { isDoing } from "./mark";
import { keyOf, type Scene } from "./scene";

interface Props {
  scene: Scene;
  className: string;
  children: ReactNode;
}

export class Moves extends Component<Props> {
  private readonly root = createRef<HTMLDivElement>();

  override componentDidMount() {
    if (this.root.current) motion.arrive(this.root.current, "board");
  }

  override getSnapshotBeforeUpdate(old: Props): motion.Before | null {
    const same = old.scene === this.props.scene || keyOf(old.scene) === keyOf(this.props.scene);
    return same || !this.root.current ? null : motion.before(this.root.current);
  }

  override componentDidUpdate(old: Props, _: unknown, was: motion.Before | null) {
    if (was && this.root.current) play(this.root.current, old.scene, this.props.scene, was);
  }

  override render() {
    return (
      <div className={this.props.className} ref={this.root}>
        {this.props.children}
      </div>
    );
  }
}

/** If two things happen together, the one that needs an answer moves, and the other is just there. */
export function play(root: HTMLElement, from: Scene, to: Scene, was: motion.Before) {
  if (from.agent.word !== to.agent.word) {
    const flows = isDoing(from.agent.face) && isDoing(to.agent.face);
    motion.agent(root, was, {
      face: !flows && from.agent.face !== to.agent.face,
      under: from.agent.under !== to.agent.under,
    });
  }

  const [old, slot] = [from.slot, to.slot];
  const newSlot = slot?.id !== old?.id;
  const samePoint = from.point.id === to.point.id && from.point.kind === to.point.kind;
  const answered =
    newSlot &&
    ((slot?.kind === "settled" && old?.kind === "question") || (slot?.kind === "clashed" && old?.kind === "clash"));

  record(root, from, to, answered ? slot.number : null);

  if (answered) {
    motion.settled(root, motion.one(root, `.rows [data-place="${slot.number}"]`), was);
    if (samePoint) motion.keep(root, was);
    return;
  }
  if (samePoint) motion.keep(root, was);
  else motion.heard(root, was);

  if (!slot) return motion.quiet(root, was);
  if (slot.kind === "answer") {
    if (newSlot && old?.kind !== "question") return motion.speak(root, was);
    if (newSlot) {
      motion.quiet(root, was);
      return motion.ask(root, 80);
    }
    if (old?.kind === "answer" && old.speaking !== slot.speaking) motion.quiet(root, was);
    return;
  }
  if (!newSlot) {
    const offChanged =
      (slot.kind === "question" || slot.kind === "clash") && old?.kind === slot.kind && slot.off !== old.off;
    if (offChanged) motion.quiet(root, was);
    return;
  }
  if (old) motion.quiet(root, was);
  if (slot.kind === "hand") return motion.hand(root);
  if (slot.kind === "clash") return motion.clash(root, samePoint ? 0 : 420);
  // The title is read first when both are new.
  motion.ask(root, samePoint ? 0 : 420);
}

function record(root: HTMLElement, from: Scene, to: Scene, landing: number | null) {
  if (from.page !== to.page) return motion.turnPage(root);
  const before = new Map(from.rows.map((row) => [row.number, row]));
  const changed = to.rows.filter((row) => {
    const old = before.get(row.number);
    if (row.number === landing) return false;
    return !old || JSON.stringify(old.title) !== JSON.stringify(row.title);
  });
  const rows = changed.map((row) => motion.one(root, `.rows [data-place="${row.number}"]`));
  motion.land(rows.filter((el) => el !== null));
}
