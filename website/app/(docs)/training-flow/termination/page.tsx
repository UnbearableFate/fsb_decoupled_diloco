import type { Metadata } from "next";
import { CodeReference } from "../../../components/CodeReference";
import { Callout } from "../../../components/Content";
import { DocsPage } from "../../../components/DocsPage";
import { GlossaryTerm } from "../../../components/GlossaryTerm";

export const metadata: Metadata = {
  title: "停止与终态：源码执行路径",
  description: "解释 FS-DiLoCo 的关闭触发、drain、最后回执、硬崩溃上界、尾部合并与最终记账。",
};

const toc = [
  { id: "why-terminal", label: "为什么需要终态协议" },
  { id: "close-reason", label: "1. 选择关闭原因" },
  { id: "preclose", label: "2. 可选 preclose" },
  { id: "drain", label: "3. Drain 与 Learner 回执" },
  { id: "hard-crash", label: "4. 硬崩溃记账" },
  { id: "visibility", label: "5. Proposal 可见性窗口" },
  { id: "terminal-merge", label: "6. 受限尾部合并" },
  { id: "finalize", label: "7. 最终化与验证" },
  { id: "restart-terminal", label: "终态期间 Syncer 重启" },
];

export default function TerminationPage() {
  return (
    <DocsPage
      eyebrow="TERMINAL PATH"
      title="停止与终态：源码执行路径"
      lede="停止训练不是直接结束所有进程。FS-DiLoCo 先冻结成员范围，让正在运行的 Learner 完成当前 cycle，再为每份已处理数据和 proposal 记录明确结果。"
      toc={toc}
      previous={{ href: "/training-flow/fault-tolerance", label: "故障与容错" }}
      next={{ href: "/reference", label: "Reference" }}
    >
      <section id="why-terminal">
        <h2>为什么需要终态协议</h2>
        <p>
          如果在达到训练目标时立即杀掉所有 Learner，内存中已完成但尚未发布的工作、已经发布但尚未摄取的 receipt，
          以及等待选择的 proposal 都会失去明确去向。终态协议把这些边界转成 SQLite 中可审计的状态。
        </p>
        <div className="terminal-overview">
          {[
            ["OPEN", "正常准入和合并"],
            ["PRECLOSING", "可选地接收截止时间前已经创建的准入请求"],
            ["CLOSING", "冻结 current contributor fence 集合"],
            ["DRAINING", "等待 Learner 完成当前 cycle 并回执"],
            ["FINALIZED", "处置剩余 proposal 和 token，发布 terminal"],
          ].map(([state, detail]) => (
            <div key={state}><code>{state}</code><p>{detail}</p></div>
          ))}
        </div>
      </section>

      <section id="close-reason">
        <h2>1. 选择关闭原因</h2>
        <p>
          Syncer 每次完成准入和 proposal 摄取后，调用
          <CodeReference module="fs_diloco.runtime.services.terminal" symbol="terminal_close_reason" />
          。函数只读取状态，不修改 authority。它按 <code>terminal.admission_close_policy</code> 判断以下触发器：
        </p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>策略或状态</th><th>触发条件</th><th>关闭原因</th></tr></thead>
            <tbody>
              <tr><td><code>global_target</code></td><td>达到 outer step 或 direct applied token 目标。</td><td><code>configured_target</code></td></tr>
              <tr><td><code>global_target_or_launch_budget</code></td><td>达到训练目标；或 scaling 的 launch budget 已用完、无活动 reservation 且容量仍低。</td><td><code>configured_target</code> 或 <code>launch_budget_exhausted</code></td></tr>
              <tr><td><code>manual</code></td><td>存在与 run 和 descriptor 匹配的不可变 manual-close request。</td><td>包含 request ID 与操作原因。</td></tr>
              <tr><td><code>deadline</code></td><td>从 genesis commit 起已达到配置的秒数。</td><td><code>configured_deadline</code></td></tr>
              <tr><td>恢复已有终态</td><td>controller 已处于 preclosing、closing 或 draining。</td><td>沿用持久化 reason，或使用 <code>resumed_terminal_close</code>。</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <section id="preclose">
        <h2>2. 可选 preclose</h2>
        <p>
          当 <code>allow_preclose_admission_during_drain=true</code> 时，
          <CodeReference
            module="fs_diloco.runtime.services.terminal"
            owner="TerminalService"
            symbol="finalize"
            kind="method"
          />
          先调用 <code>begin_terminal_preclose()</code>，把 close intent 的 wall-clock 时间和 registration
          可见性截止时间写入 authority。
        </p>
        <p>
          在截止前，Syncer 反复运行 <code>_admit_requests(..., created_at_lte=cutoff)</code>。
          只有请求自身的 <code>created_at</code> 不晚于已经冻结的 cutoff 才能继续处理；后创建的请求不会因为目录可见性先后不同而进入成员集合。
        </p>
      </section>

      <section id="drain">
        <h2>3. Drain 与 Learner 回执</h2>
        <p>
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderSession"
            symbol="begin_terminal_close"
            kind="method"
          />
          冻结 current contributor fences、增加 terminal generation，并为每个 current instance 建立
          <code>awaiting_ack</code> 行。随后
          <CodeReference
            module="fs_diloco.storage.control"
            owner="ControlPublisher"
            symbol="publish_drain"
            kind="method"
          />
          发布 epoch-fenced drain control。
        </p>
        <Callout title="Learner 会先完成当前 cycle" tone="success">
          <p>
            Learner 只在 cycle 边界检查 drain。已经进入 inner-step 循环的 Learner 会完成本轮训练，发布 payload、receipt、proposal 和 pointer，
            等待 receipt barrier 后，再调用
            <CodeReference module="fs_diloco.storage.control" symbol="publish_terminal_ack" />
            。因此 terminal ack 中的 <code>final_cycle_seq</code> 和 <code>final_update_id</code> 对应最后一轮已发布证据。
          </p>
        </Callout>
        <p>
          若 Learner 在开始新 cycle 前看到 drain，它直接回执上一 cycle 的序号和 update ID，不再读取新的训练 batch。
          若 Learner 已看到 terminal，则无需再发布 ack，直接结束。
        </p>
      </section>

      <section id="hard-crash">
        <h2>4. 硬崩溃记账</h2>
        <p>
          Syncer 在 <code>drain_ack_timeout_seconds</code> 内反复摄取 receipt、proposal 和 terminal ack。
          截止时间后仍处于 <code>awaiting_ack</code> 的 contributor 被视为硬崩溃：进程无法报告最后一轮具体完成到哪里。
        </p>
        <p>
          <CodeReference
            module="fs_diloco.runtime.services.terminal"
            owner="TerminalService"
            symbol="_adjudicate_hard_crashes"
            kind="method"
          />
          为每个未回执 instance 记录一个上界：
          <code>inner_steps × gradient_accumulation_steps × micro_batch_size × block_size</code>。
          这个值不是声称丢失了这么多 token，而是表示无法观测区间最多包含一个配置 cycle 的 token。
        </p>
        <p>
          已正常回执的 contributor 使用精确 <code>final_cycle_seq</code> 和 <code>final_update_id</code>；其 hard-crash gap 为 0。
          多个硬崩溃 instance 的上界分别记录并求和，不能相互抵消。
        </p>
      </section>

      <section id="visibility">
        <h2>5. Proposal 可见性窗口</h2>
        <p>
          收齐或裁决 ack 后，
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderSession"
            symbol="begin_terminal_proposal_visibility"
            kind="method"
          />
          进入 proposal visibility 窗口。Syncer 继续摄取，直到所有正常 ack 声明的 final update 都已出现在 authority，
          或 <code>proposal_visibility_grace_seconds</code> 到期。
        </p>
        <p>
          <CodeReference module="fs_diloco.runtime.syncer" symbol="_terminal_snapshot_allows_proposal" />
          只允许 frozen fence 中仍在等待 ack 的 proposal，或与正常 ack 的 <code>final_update_id</code> 完全相同的 proposal。
          其他迟到、旧 instance 或未声明的 proposal 不能穿过终态成员快照。
        </p>
      </section>

      <section id="terminal-merge">
        <h2>6. 受限尾部合并</h2>
        <p>
          正常训练需要 <code>sync.quorum_min</code>。终态时，剩余合法 proposal 可能少于这个数量，因此
          <CodeReference
            module="fs_diloco.runtime.services.terminal"
            owner="TerminalService"
            symbol="finalize"
            kind="method"
          />
          以 <code>quorum_min=1</code> 调用同一个
          <CodeReference
            module="fs_diloco.runtime.services.merge"
            owner="MergeService"
            symbol="merge_once"
            kind="method"
          />
          ，但提交次数不得超过 <code>terminal.max_terminal_merges</code>。
        </p>
        <p>
          terminal generation 和 merge limit 会传入 <code>commit_merge()</code>。authority 在事务内确认 controller 仍处于 closing/draining、
          generation 相同且预算未用完。遇到 contributor fence conflict 时，TerminalService 使用有界冲突预算重试；没有 batch 或预算耗尽时停止尾部合并。
        </p>
      </section>

      <section id="finalize">
        <h2>7. 最终化与验证</h2>
        <p>
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderSession"
            symbol="finalize_terminal"
            kind="method"
          />
          处置仍未应用的 update，汇总 token ledger，并写入 terminal record。Syncer 再调用
          <CodeReference
            module="fs_diloco.storage.control"
            owner="ControlPublisher"
            symbol="publish_terminal"
            kind="method"
          />
          发布 epoch-scoped terminal 和固定路径摘要。终态 SQLite 行继续作为完整运行记录。
        </p>
        <div className="terminal-verification">
          <article><strong>版本</strong><p>latest committed version 与 terminal 记录一致，版本号连续。</p></article>
          <article><strong>成员</strong><p>terminal contributor fence 集合固定；每个实例为 acked 或 hard_crash。</p></article>
          <article><strong>Proposal</strong><p>每份已摄取 update 有 applied、dropped 或终态处置。</p></article>
          <article><strong>Token</strong><p>processed、local discarded、direct applied、dropped、unpublished 和 hard-crash gap 上界保持协议定义的平衡。</p></article>
          <article><strong>控制发布</strong><p>terminal control 的 run、epoch、owner 和 generation 与 authority 相符。</p></article>
          <article><strong>检查</strong><p><code>fs_diloco.tools.analysis</code> 可要求 terminal、预期 contributor 数和预期全局步数。</p></article>
        </div>
      </section>

      <section id="restart-terminal">
        <h2>终态期间 Syncer 重启</h2>
        <p>
          controller 的 state、reason、generation、各 visibility deadline、terminal merge count 和 contributor fence 快照都保存在 authority。
          新 Syncer 获得新 epoch 后，<CodeReference module="fs_diloco.runtime.services.terminal" symbol="terminal_close_reason" />
          返回已有 reason，<code>TerminalService.finalize()</code> 从当前持久状态继续，而不是重新选择成员或重置截止时间。
        </p>
        <p>
          因此 <GlossaryTerm id="terminal">终态</GlossaryTerm> 是一个可恢复状态机，不是只存在于某个进程内存中的清理回调。
          已经 finalized 的运行在 Syncer 启动时直接重新发布 terminal control 并退出。
        </p>
      </section>
    </DocsPage>
  );
}
