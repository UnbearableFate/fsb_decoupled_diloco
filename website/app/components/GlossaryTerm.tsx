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
    description: "一个独立运行的进程或 PBS 作业。它有自己的内存和生命周期，通过共享文件与其他进程协作。",
  },
  learner: {
    name: "Learner",
    english: "learner",
    description: "执行本地训练的进程。Learner 读取自己的数据分片，更新本地模型，然后发布参数、proposal 和 cycle receipt。",
    reference: "/reference/fs_diloco/runtime/learner#run_admitted_learner",
  },
  syncer: {
    name: "Syncer",
    english: "syncer",
    description: "选择并合并 Learner 结果的进程。同一时刻只有获得有效 leader lease 的 Syncer 能修改权威状态。",
    reference: "/reference/fs_diloco/runtime/syncer#run_fenced_syncer",
  },
  authority: {
    name: "权威状态",
    english: "authority",
    description: "决定系统当前事实的 SQLite 数据库。成员、版本、选择、token 去向和终态都以它为准。",
    reference: "/reference/fs_diloco/storage/authority#class-leaderauthority",
  },
  admission: {
    name: "准入",
    english: "admission",
    description: "Learner 加载 Torch 和模型之前完成的授权检查。准入把一个实际进程绑定到一个逻辑 stream。",
    reference: "/reference/fs_diloco/storage/admission#class-admissioncontext",
  },
  "leader-lease": {
    name: "Leader 租约",
    english: "leader lease",
    description: "有明确到期时间的唯一写入许可。当前 Syncer 必须续租；租约安全到期后，新候选进程才能接管。",
    reference: "/reference/fs_diloco/storage/authority#leaderauthority-acquire_leader",
  },
  epoch: {
    name: "任期编号",
    english: "epoch",
    description: "每次新的 Syncer leader 或 stream instance 生效时递增的整数，用来区分新旧所有者。",
  },
  fence: {
    name: "隔离凭证",
    english: "fence",
    description: "把角色身份、epoch 和内容身份绑定在一起的数据。写入前检查它，可以阻止已被替换的旧进程继续提交。",
    reference: "/reference/fs_diloco/protocol/contributor#class-contributorfence",
  },
  stream: {
    name: "逻辑训练流",
    english: "stream",
    description: "长期存在的 contributor 身份和数据分片编号。实际 Learner 可以替换，但该 stream 的 cycle 序号和数据游标保持连续。",
  },
  instance: {
    name: "进程实例",
    english: "instance / incarnation",
    description: "某个 stream 在一段时间内使用的具体 Learner 进程。替换后生成新 instance，并增加 stream epoch。",
  },
  token: {
    name: "训练 Token",
    english: "token",
    description: "模型处理的离散文本编号。本文用 token 数衡量本地更新处理了多少训练数据，不是 API key。",
  },
  cycle: {
    name: "本地训练周期",
    english: "cycle",
    description: "Learner 从一个全局版本开始，完成固定数量 inner step，然后发布 receipt 和可选 proposal 的完整区间。",
  },
  "cycle-receipt": {
    name: "周期回执",
    english: "cycle receipt",
    description: "记录一个 cycle 的处理量、数据游标和哈希链的不可变 JSON，用于检查重启后是否重复或跳过数据。",
    reference: "/reference/fs_diloco/protocol/cycle_receipt#class-cyclereceiptv1",
  },
  proposal: {
    name: "本地更新提案",
    english: "proposal",
    description: "Learner 提交给 Syncer 的候选更新元数据。它引用完整本地参数，并绑定 base version、token 数、receipt 和 fence。",
    reference: "/reference/fs_diloco/protocol/proposal#class-fullupdateproposalv2",
  },
  quorum: {
    name: "最小参与数量",
    english: "quorum",
    description: "一次正常合并至少需要的不同 stream proposal 数量。quorum_min 是最低数量，quorum_max 是单次最多数量。",
  },
  staleness: {
    name: "版本陈旧度",
    english: "staleness",
    description: "当前全局版本减去 proposal 的 base version。陈旧度越大，当前公式给予 proposal 的权重越低。",
    reference: "/reference/fs_diloco/protocol/merge#staleness",
  },
  rebase: {
    name: "重放本地增量",
    english: "rebase",
    description: "先计算本地模型相对旧 anchor 的变化，再把同一变化加到新的全局参数上，以保留部分本地工作。",
  },
  immutable: {
    name: "不可变对象",
    english: "immutable object",
    description: "发布后不允许修改内容和写权限的文件。同一路径只能精确重放相同内容，不同内容必须使用新路径。",
  },
  sha256: {
    name: "SHA-256 内容摘要",
    english: "SHA-256",
    description: "把任意长度内容映射为固定长度字符串的算法。项目用它发现文件损坏、身份错配或读取期间替换。",
  },
  checkpoint: {
    name: "检查点",
    english: "checkpoint",
    description: "可恢复训练的一组已提交状态：全局参数、外层优化器状态、参数索引，以及 authority 中引用这些文件的 version 行。",
  },
  cursor: {
    name: "数据游标",
    english: "data cursor",
    description: "一个 stream 已经摄取到的数据块位置。替换 Learner 从 authority 记录的这个位置继续。",
  },
  drain: {
    name: "排空",
    english: "drain",
    description: "停止创建新 cycle，同时允许正在执行的 cycle 完成并发布最后证据的阶段。它不是立即中断进程。",
  },
  terminal: {
    name: "终态",
    english: "terminal state",
    description: "运行已经关闭成员、处理最后回执和 proposal，并为剩余 token 建立明确去向的持久状态。",
    reference: "/reference/fs_diloco/runtime/services/terminal#class-terminalservice",
  },
  "hard-crash": {
    name: "硬崩溃",
    english: "hard crash",
    description: "终态截止前没有发布 terminal ack 的当前 Learner。系统无法知道其最后内存进度，因此记录一个 cycle 的 token gap 上界。",
  },
  pbs: {
    name: "PBS 作业调度器",
    english: "PBS",
    description: "集群中接受、排队、启动和结束计算作业的系统。FS-DiLoCo 使用它提交和查询 Learner 作业。",
  },
  "scheduler-uncertainty": {
    name: "调度器不确定状态",
    english: "scheduler uncertainty",
    description: "系统不能可靠判断 PBS 是否接受或结束某个作业的状态。代码保留证据并继续查询，超时后转为人工判断。",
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
            <span id={descriptionId} className="glossary-description">{entry.description}</span>
            <span className="glossary-card-actions">
              {entry.reference ? <a href={entry.reference}>查看对应 Reference →</a> : <span />}
              <button ref={closeButtonRef} type="button" onClick={() => setOpen(false)}>关闭</button>
            </span>
            </div>
          </div>,
          document.body,
        )
        : null}
    </span>
  );
}
