import type { Metadata } from "next";
import { CodeReference } from "../../../components/CodeReference";
import { Callout } from "../../../components/Content";
import { DocsPage } from "../../../components/DocsPage";

export const metadata: Metadata = {
  title: "故障与容错：源码恢复路径",
  description: "解释当前四表 authority、create-only 文件和 PBS 证据形成的故障边界。",
};

const toc = [
  { id: "initializer", label: "Initializer crash" },
  { id: "learner", label: "Learner crash" },
  { id: "leader", label: "Syncer failover" },
  { id: "publication", label: "File-before-SQL" },
  { id: "scheduler", label: "Scheduler uncertainty" },
  { id: "terminal", label: "终态与清理" },
];

export default function FaultTolerancePage() {
  return (
    <DocsPage
      eyebrow="FAILURE PATHS"
      title="故障与容错：源码恢复路径"
      lede="当前设计把失败限制在少量可解释状态：staging 或 final root、四表 transaction、create-only attempt，以及带 request ID 的 PBS pending launch。"
      toc={toc}
      previous={{ href: "/training-flow/normal", label: "正常训练" }}
      next={{ href: "/training-flow/termination", label: "停止与终态" }}
    >
      <section id="initializer">
        <h2>Initializer crash</h2>
        <p>
          <CodeReference module="fs_diloco.tools.init_run" symbol="initialize_run" />
          只在隐藏 UUID staging sibling 中修改文件。final rename 前崩溃不会产生可运行 root；rename 后崩溃时，
          重试会重新验证 config、run record、四表初始行、genesis weights 和 outer sidecar，再把同一运行报告为 recovered。
        </p>
        <p>
          <CodeReference module="fs_diloco.storage.run_initializer" symbol="publish_staged_run" />
          不覆盖已有 final root。并发 initializer 只有一个能占用目标名称，失败者必须验证赢家后只删除自己的 staging sibling。
        </p>
      </section>

      <section id="learner">
        <h2>Learner crash</h2>
        <p>
          注册、inner-cycle 声明和 local-update publication 都是独立的 SQLite transaction。
          声明 transaction 同时推进 slot cursor/steps 并插入 contribution 行；响应丢失时，
          <code>LearnerAuthority</code> 从相同主键和单调进度识别已经提交的结果。
        </p>
        <p>
          Learner 在声明后、文件发布前或 SQL publication 前崩溃，都会留下明确状态：只有声明行，
          或声明行加无引用 attempt。Replacement 先 fence 旧 owner，再使用 slot 的稳定 cursor 和 steps 恢复；
          不读取历史目录来猜测进度。
        </p>
        <p>
          PBS replacement 已有终止证据；allocation-local replacement 则先确认旧进程退出。两条路径随后调用
          <CodeReference module="fs_diloco.storage.artifact_cleanup" symbol="cleanup_fenced_learner_updates" />
          ，用完整 contribution 引用集保护已发布 update，并在提交 replacement 前清理旧 identity 的无引用 attempt。
        </p>
      </section>

      <section id="leader">
        <h2>Syncer failover</h2>
        <p>
          <CodeReference module="fs_diloco.runtime.syncer_entrypoint" symbol="acquire_candidate" />
          只在旧 lease 已安全过期时获取更高 epoch。所有正常 merge、capacity 和 terminal command 都携带
          <code>(owner_id, epoch)</code> fence，并在 transaction 内重新检查 lease 与 clock-skew margin。
        </p>
        <p>旧 Syncer 即使进程仍存活，也无法在新的 epoch 后提交 global、修改 slot 或完成终态。</p>
      </section>

      <section id="publication">
        <h2>File-before-SQL</h2>
        <p>
          <CodeReference
            module="fs_diloco.runtime.services.merge"
            owner="MergeService"
            symbol="merge_once"
            kind="method"
          />
          先以 UUID attempt 名 create-only 发布 weights 与 outer sidecar，再执行 leader-fenced G→G+1 transaction。
          SQL 已提交后，<code>global_model.weight_relative_path</code> 是唯一正式引用；SQL 前崩溃产生的文件永远不被自动采纳。
        </p>
        <Callout title="稳定损坏" tone="warning">
          <p>表已引用的文件缺失、非普通文件或无法解码属于稳定错误，运行进入 error；实现不会跳过坏候选或回退到历史版本。</p>
        </Callout>
      </section>

      <section id="scheduler">
        <h2>Scheduler uncertainty</h2>
        <p>
          Capacity service 在 qsub 前把 slot pending state 推进到 <code>submitting</code>。如果 qsub 返回值不足以证明结果，
          它使用同一个 launch request ID 查询 bounded live 与 historical PBS 视图。唯一匹配可恢复 job ID，
          明确缺席可回到 planned；查询不完整或匹配不唯一则保持 <code>uncertain</code> 或进入 <code>manual_review</code>。
        </p>
        <p>没有唯一证据时禁止再次 qsub。操作员处置也必须绑定当前 request ID、revision 和 expected state。</p>
      </section>

      <section id="terminal">
        <h2>终态与清理</h2>
        <p>
          达到 K 后，preclosing 只解决已有 pending launch，draining 只收集每个 slot 的终态结果。
          Deadline 本身不能证明 hard crash；只有 live 或 historical PBS 明确 finished 才能写入该 resolution。
          全部 slot 解决后，Syncer 在一个 transaction 中写入 finalized 时间、训练时长、最终 mean loss 和报告数，并清空 leader lease。
        </p>
        <p>
          Learner 读取终态 K 后，在 ack 和退出前删除自己发布的全部 update。Syncer 完成 finalization 后删除
          K 之前的 global artifact，只保留 final weights 与 outer sidecar。两项 actor cleanup 都保留 SQLite
          contribution 元数据，因此 finalization 与生产 reader 不依赖已删除的旧 payload。
        </p>
        <p>
          <CodeReference module="fs_diloco.tools.clean_run" symbol="build_cleanup_plan" />
          随后仍要求 terminal phase、空 lease、Actor 静止、完整 SQLite 引用集和常规文件身份。
          <CodeReference module="fs_diloco.tools.clean_run" symbol="execute_cleanup" />
          在删除前重建同一计划并逐项复核 parent directory handle、inode、大小和 mtime；任何变化都拒绝继续。
        </p>
      </section>
    </DocsPage>
  );
}
