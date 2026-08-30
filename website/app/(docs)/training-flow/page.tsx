import type { Metadata } from "next";
import { CodeReference } from "../../components/CodeReference";
import { Callout } from "../../components/Content";
import { DocsPage } from "../../components/DocsPage";
import { GlossaryTerm } from "../../components/GlossaryTerm";

export const metadata: Metadata = {
  title: "训练流程总览",
  description: "从 current run 初始化到 finalized run_state 的四表训练流程总览。",
};

const toc = [
  { id: "overview", label: "端到端流程" },
  { id: "authority", label: "四表 source of truth" },
  { id: "publication", label: "文件与事务顺序" },
  { id: "paths", label: "深入阅读" },
];

export default function TrainingFlowPage() {
  return (
    <DocsPage
      eyebrow="SOURCE WALKTHROUGH"
      title="训练流程总览"
      lede="FS-DiLoCo 用四张 SQLite 表协调独立 Learner 与 Syncer。Safetensors 只保存大张量；是否正式存在由表中的规范相对路径决定。"
      toc={toc}
      previous={{ href: "/architecture", label: "Architecture" }}
      next={{ href: "/training-flow/normal", label: "正常训练" }}
    >
      <section id="overview">
        <h2>端到端流程</h2>
        <ol className="steps">
          <li><span>1</span><div><strong>Compute initializer 发布完整 run。</strong><p>写入 config、run record、四表初始行、slot、genesis weights 和 outer sidecar，再原子 rename。</p></div></li>
          <li><span>2</span><div><strong>Launcher 持久化 pending launch 并提交 Actor。</strong><p>每个 Learner 使用唯一 request ID、stream、placement 和 PBS job identity 注册到 slot。</p></div></li>
          <li><span>3</span><div><strong>Learner 训练完整 inner cycle。</strong><p>先声明 current-base contribution，再 create-only 发布 update，最后把路径与 snapshot 数据写回同一行。</p></div></li>
          <li><span>4</span><div><strong>Syncer 冻结 current-base candidates。</strong><p>达到 quorum 后执行 staged grace，用 tokens²/steps 权重流式归约并提交精确 G+1。</p></div></li>
          <li><span>5</span><div><strong>达到 K 后关闭。</strong><p>先解决 pending launch，再收集 slot 终态结果；全部解决后把 finalized 指标写入 run_state。</p></div></li>
        </ol>
      </section>

      <section id="authority">
        <h2>四表 source of truth</h2>
        <div className="definition-list wide">
          <div><code>global_model</code><p>唯一 committed 版本 G 与当前 weights 相对路径。</p></div>
          <div><code>run_state</code><p>phase、leader fence、capacity 聚合状态、终态时间与正式指标。</p></div>
          <div><code>learner_slots</code><p>固定 stream 的 current owner、进度、pending launch 和终态 resolution。</p></div>
          <div><code>learner_contributions</code><p>一个 base 与 Learner 的声明/publication snapshot；merge commit 后删除该 base。</p></div>
        </div>
        <p>
          <GlossaryTerm id="authority">Authority</GlossaryTerm> 是正式状态；日志、metrics 与 diagnostics 只帮助定位问题。
          <CodeReference module="fs_diloco.storage.authority" symbol="AnalysisAuthority" kind="class" />
          为分析和清理提供 query-only 投影。
        </p>
      </section>

      <section id="publication">
        <h2>文件与事务顺序</h2>
        <p>
          大张量始终先用 UUID attempt 名 create-only 发布，再通过受 fence 保护的 SQLite transaction 建立引用。
          文件已存在但没有表引用只是可清理 residue；表已引用但文件缺失则是稳定错误，不能猜测或回退。
        </p>
        <Callout title="Commit point" tone="note">
          <p>全局版本只有在 <code>commit_normal_global</code> transaction 成功后才存在。目录扫描和文件时间不能替代这个事实。</p>
        </Callout>
      </section>

      <section id="paths">
        <h2>深入阅读</h2>
        <div className="next-grid">
          <a href="/training-flow/normal"><strong>正常训练</strong><p>注册、完整 cycle、contribution、staged grace 与 merge。</p></a>
          <a href="/training-flow/fault-tolerance"><strong>故障与容错</strong><p>Crash prefix、leader failover、scheduler uncertainty 与安全清理。</p></a>
          <a href="/training-flow/termination"><strong>停止与终态</strong><p>Preclosing、draining、slot resolution 与 finalized 指标。</p></a>
        </div>
        <p>
          实际 Learner 主循环见
          <CodeReference module="fs_diloco.runtime.learner" symbol="run_registered_learner" />。
        </p>
      </section>
    </DocsPage>
  );
}
