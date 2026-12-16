// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// If a screen breaks, say so plainly and keep the rest of the app usable, instead of a blank window.

import * as React from "react";
import { BUILD_ID, VERSION } from "@/build";
import { PRODUCT_NAME } from "@/lib/edition";
import { currentCamera } from "@/lib/api";
import { useReport } from "@/store/report";

interface Props {
  /** Where it sits, for the copied details ("page: patches", "app"). */
  where: string;
  children: React.ReactNode;
}

interface State {
  error: Error | null;
  stack: string;
  copied: boolean;
}

export class ErrorBoundary extends React.Component<Props, State> {
  state: State = { error: null, stack: "", copied: false };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  componentDidCatch(_: Error, info: React.ErrorInfo) {
    this.setState({ stack: info.componentStack ?? "" });
  }

  details() {
    const e = this.state.error;
    return [`${PRODUCT_NAME} ${VERSION} (build ${BUILD_ID})`, `where: ${this.props.where}`, `error: ${e?.name}: ${e?.message}`, e?.stack ?? "", this.state.stack].join("\n");
  }

  render() {
    if (!this.state.error) return this.props.children;
    const btn = "inline-flex h-9 items-center rounded-md border border-border px-4 text-sm font-medium outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring/60";
    return (
      <div role="alert" className="mx-auto mt-10 max-w-[560px] rounded-xl border border-unknown/40 bg-unknown/[0.06] p-6">
        <h2 className="text-[17px] font-semibold tracking-[-0.01em]">This screen hit a problem</h2>
        <p className="mt-2 text-[13.5px] leading-relaxed text-foreground/85">
          The screen stopped drawing because of a fault in the app. A fault here sends nothing to a camera. Your choices are kept.
        </p>
        <p className="selectable mt-3 rounded-md border bg-background/60 px-3 py-2 font-mono text-[12px] text-muted-foreground">
          {this.state.error.name}: {this.state.error.message}
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" className={btn} onClick={() => this.setState({ error: null, stack: "", copied: false })}>
            Try again
          </button>
          <button type="button"
            className={btn}
            onClick={() => {
              void navigator.clipboard?.writeText(this.details());
              this.setState({ copied: true });
            }}
          >
            {this.state.copied ? "Copied" : "Copy details"}
          </button>
          <button type="button"
            className={btn}
            onClick={() => useReport.getState().open({ kind: "problem", note: "", camera: currentCamera(), error: this.details(), demo: false })}
          >
            Report this problem
          </button>
          <button type="button"
            className={btn}
            onClick={() => {
              window.location.hash = "/start";
              this.setState({ error: null, stack: "", copied: false });
            }}
          >
            Go to Start
          </button>
        </div>
      </div>
    );
  }
}
