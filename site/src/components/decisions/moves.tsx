// Plays what changed on the decisions' pages, like the board's moves do for the board.

import { Component, createRef, type ReactNode } from "react";
import * as motion from "@/lib/motion";

interface Props {
  /** Its name among the pages. One decision is another page than the next one. */
  page: string;
  className: string;
  /** What's being read is there. */
  ready: boolean;
  view?: "map" | "list";
  picked?: string | null;
  /** Changes when something on the page can have another place, or is new. */
  things: unknown;
  children: ReactNode;
}

export class Moves extends Component<Props> {
  private readonly root = createRef<HTMLDivElement>();

  override componentDidMount() {
    const { page, ready, view } = this.props;
    if (!this.root.current) return;
    // A decision is always opened at its top, also from far down the list.
    if (!view) window.scrollTo(0, 0);
    const titleCame = motion.arrive(this.root.current, page);
    if (ready && view) motion.draw(this.root.current, titleCame);
  }

  override componentWillUnmount() {
    motion.leave(this.props.page);
  }

  override getSnapshotBeforeUpdate(old: Props): motion.Before | null {
    const { ready, view, picked, things } = this.props;
    const same = old.ready === ready && old.view === view && old.picked === picked && old.things === things;
    return same || !this.root.current ? null : motion.before(this.root.current);
  }

  override componentDidUpdate(old: Props, _: unknown, was: motion.Before | null) {
    const { ready, view, picked, things } = this.props;
    const root = this.root.current;
    if (!root || !was || !ready) return;
    if (!old.ready) {
      motion.come(root);
      if (view) motion.draw(root);
      return;
    }
    if (old.view !== view) return motion.draw(root);
    if (old.things !== things) motion.rearrange(root, was);
    if (old.picked !== picked) motion.pick(root, was);
  }

  override render() {
    return (
      <div className={this.props.className} ref={this.root}>
        {this.props.children}
      </div>
    );
  }
}
