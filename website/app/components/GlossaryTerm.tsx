"use client";

import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";

type GlossaryEntry = {
  name: string;
  english: string;
  description: string;
  reference?: string;
};

const glossary: Record<string, GlossaryEntry> = {
  actor: {
    name: "Actor",
    english: "actor",
    description: "一个独立运行的进程或 PBS 作业。它有自己的内存和生命周期，通过共享文件与四表 authority 协作。",
  },
  learner: {
    name: "Learner",
    english: "learner",
    description: "执行本地训练的进程。Learner 注册到一个 slot，完成完整 inner cycle，并发布 current-base contribution。",
    reference: "/reference/fs_diloco/runtime/learner#run_registered_learner",
  },
  syncer: {
    name: "Syncer",
    english: "syncer",
    description: "选择并合并 current-base contribution 的进程。同一时刻只有获得有效 leader lease 的 Syncer 能修改全局与终态。",
    reference: "/reference/fs_diloco/runtime/syncer#run_fenced_syncer",
  },
  authority: {
    name: "权威状态",
    english: "authority",
    description: "决定系统当前事实的四表 SQLite 数据库。全局版本、运行阶段、slot ownership 和 contribution 都以它为准。",
    reference: "/reference/fs_diloco/storage/authority#class-analysisauthority",
  },
  "leader-lease": {
    name: "Leader 租约",
    english: "leader lease",
    description: "有明确到期时间的唯一 Syncer business-write 许可。每次 transaction 仍需检查 owner、epoch、expiry 和 clock-skew margin。",
  },
  fence: {
    name: "隔离凭证",
    english: "fence",
    description: "把当前 owner 与单调 epoch 或 slot 身份绑定的写入条件，用来拒绝已经被替换的旧进程。",
  },
  contribution: {
    name: "本地贡献",
    english: "contribution",
    description: "一个 Learner 对精确 base G 的单行声明与 publication snapshot，包含 tensor 路径、steps、tokens 和 cycle mean loss。",
  },
  quorum: {
    name: "候选数量边界",
    english: "quorum",
    description: "一次正常 merge 至少需要 quorum_min 个完整 contribution，并且冻结结果不超过 quorum_max。",
  },
  terminal: {
    name: "终态",
    english: "terminal state",
    description: "运行达到 K、解决所有 pending launch 与 slot，并把正式完成时间和 loss 指标写入 run_state 的状态。",
  },
  pbs: {
    name: "PBS 作业调度器",
    english: "PBS",
    description: "集群中接受、排队、启动和结束计算作业的系统。系统使用 live 与 historical 查询证明 pending launch 或 Actor 终态。",
  },
};

export function GlossaryTerm({ id, children }: { id: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  const entry = glossary[id];

  useEffect(() => {
    if (!open) return;
    closeButtonRef.current?.focus();
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [open]);

  if (!entry) return <>{children}</>;

  return (
    <span className="glossary-popover">
      <button
        ref={buttonRef}
        type="button"
        className="glossary-term"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        {children}
      </button>
      {open && typeof document !== "undefined"
        ? createPortal(
            <div className="glossary-overlay">
              <button
                type="button"
                className="glossary-backdrop"
                aria-label="关闭名词解释"
                onClick={() => setOpen(false)}
              />
              <div
                className="glossary-card"
                role="dialog"
                aria-modal="true"
                aria-labelledby={titleId}
                aria-describedby={descriptionId}
              >
                <span className="glossary-card-label">名词解释</span>
                <strong id={titleId}>{entry.name}</strong>
                <code>{entry.english}</code>
                <span id={descriptionId} className="glossary-description">
                  {entry.description}
                </span>
                <span className="glossary-card-actions">
                  {entry.reference ? <a href={entry.reference}>查看对应 Reference →</a> : <span />}
                  <button ref={closeButtonRef} type="button" onClick={() => setOpen(false)}>
                    关闭
                  </button>
                </span>
              </div>
            </div>,
            document.body,
          )
        : null}
    </span>
  );
}
