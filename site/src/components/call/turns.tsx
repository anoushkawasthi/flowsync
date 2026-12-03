// Plays what changed when one step of a call's page becomes the next. React tells when the page is about to change, so
// things can be measured where they were, and again when it has.

import { Component, createRef, type ReactNode } from "react";
import * as motion from "@/lib/motion";

interface Props {
  className: string;
  /** Names what the page shows. Another name is what makes it move. */
  scene: string;
  children: ReactNode;
}

export class Turns extends Component<Props> {
  private readonly root = createRef<HTMLElement>();

  override getSnapshotBeforeUpdate(old: Props): motion.Before | null {
    return old.scene === this.props.scene || !this.root.current ? null : motion.before(this.root.current);
  }

  override componentDidUpdate(_: Props, __: unknown, was: motion.Before | null) {
    if (was && this.root.current) motion.turn(this.root.current, was);
  }

  override render() {
    return (
      <main className={this.props.className} ref={this.root}>
        {this.props.children}
      </main>
    );
  }
}
