import type { Metadata } from "next";
import { CodeReference } from "../../../components/CodeReference";
import { Callout } from "../../../components/Content";
import { DocsPage } from "../../../components/DocsPage";

export const metadata: Metadata = {
  title: "停止与终态：源码执行路径",
  description: "解释达到 K 后的 preclosing、draining、slot resolution 和 finalized 指标。",
};

const toc = [
  { id: "horizon", label: "1. 唯一关闭条件" },
  { id: "preclosing", label: "2. Preclosing" },
  { id: "draining", label: "3. Draining" },
  { id: "resolution", label: "4. Slot resolution" },
  { id: "finalize", label: "5. Finalize" },
  { id: "metrics", label: "6. 正式指标" },
];

export default function TerminationPage() {
  return (
    <DocsPage
      eyebrow="TERMINAL PATH"
      title="停止与终态：源码执行路径"
      lede="终态从唯一全局版本目标 K 开始。关闭期不再训练、不收 contribution、不选择候选，也不提交新的全局版本。"
      toc={toc}
      previous={{ href: "/training-flow/fault-tolerance", label: "故障与容错" }}
      next={{ href: "/reference", label: "Reference" }}
    >
      <section id="horizon">
        <h2>1. 唯一关闭条件</h2>
        <p>
          <code>sync.stop_after_outer_steps</code> 是唯一 K。正常 Syncer 只在
          <code>global_model.version == K</code> 时进入终态；G&lt;K 即使暂时没有 quorum，也保持 open。
          G&gt;K 是稳定错误。
        </p>
        <Callout title="没有第二条完成路径" tone="note">
          <p>Launch budget、walltime、人工 deadline 或 contribution 数都不能替代 K，也不能生成部分成功。</p>
        </Callout>
      </section>

      <section id="preclosing">
        <h2>2. Preclosing</h2>
        <p>
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="SyncerAuthority"
            symbol="begin_preclosing"
            kind="method"
          />
          在 leader fence、phase=open 和 G=K 同时成立时写入 close reason、terminal generation、
          close time 与 registration deadline。已有 pending launch 可以在可见性窗口内继续得到确定结果，
          但不会创建新的 capacity request。
        </p>
      </section>

      <section id="draining">
        <h2>3. Draining</h2>
        <p>
          可见性 deadline 到达且既有 pending launch 已解决后，
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="SyncerAuthority"
            symbol="begin_draining"
            kind="method"
          />
          把 current slot 置于 draining 并冻结各自的 close resume cursor。此后注册、训练、声明、publication、
          staged grace 和 merge 都由 phase fence 拒绝。
        </p>
      </section>

      <section id="resolution">
        <h2>4. Slot resolution</h2>
        <p>
          正常 Learner 观察到 draining 后停止训练，并调用
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LearnerAuthority"
            symbol="acknowledge_terminal"
            kind="method"
          />
          在一个 slot statement 中写入 <code>terminal_resolution=acked</code> 和最终 cursor。
        </p>
        <p>
          逾期本身不能写 hard crash。Terminal service 必须从 live 或 historical PBS 视图取得明确
          <code>finished</code>，才可把对应 slot 解决为 <code>hard_crash</code>；running、unknown、query failure
          或没有可核对 job ID 的 current owner 都继续阻塞完成。
        </p>
      </section>

      <section id="finalize">
        <h2>5. Finalize</h2>
        <p>
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="SyncerAuthority"
            symbol="finalize"
            kind="method"
          />
          只在 phase=draining、G=K、全部 slot 已解决、没有 pending launch 且 leader fence 仍有效时提交。
          同一 transaction 写入 <code>phase=finalized</code>、最终时间和训练时长，
          并清空 leader owner 与 lease。SQLite finalization 不读取 debug JSONL。
        </p>
      </section>

      <section id="metrics">
        <h2>6. 正式指标</h2>
        <p>
          <CodeReference module="fs_diloco.tools.analysis" symbol="read_finalized_metrics" />
          只从 finalized <code>run_state</code> 复制 <code>created_at</code>、
          <code>finalized_at</code> 和 <code>training_time_seconds</code>。Reader 验证字段完整、
          数值有限且时间自洽，但不查询 contribution 或诊断记录来重算。Learner debug 开启时，
          <CodeReference
            module="fs_diloco.observability.learner_monitor"
            symbol="LearnerMonitor"
            kind="class"
          />
          将 Learner loss 写入各自的 JSONL；Syncer debug 开启时，
          <CodeReference
            module="fs_diloco.observability.syncer_monitor"
            symbol="SyncerMonitor"
            kind="class"
          />
          从目标 global step 的完整
          <code>syncer_cycle</code> 中提供 <code>train/mean_snapshot_last_step_loss</code>。
        </p>
      </section>
    </DocsPage>
  );
}
