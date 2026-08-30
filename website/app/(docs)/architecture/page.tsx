import type { Metadata } from "next";
import { CodeReference } from "../../components/CodeReference";
import { Callout } from "../../components/Content";
import { DocsPage } from "../../components/DocsPage";

export const metadata: Metadata = {
  title: "Architecture",
  description: "Current run root、四表 authority、Actor roles 和 file-before-SQL publication。",
};

const toc = [
  { id: "layers", label: "层与职责" },
  { id: "run-root", label: "Run root" },
  { id: "learner", label: "Learner path" },
  { id: "syncer", label: "Syncer path" },
  { id: "publication", label: "Publication invariant" },
  { id: "failure", label: "故障边界" },
];

export default function ArchitecturePage() {
  return (
    <DocsPage
      eyebrow="SYSTEM DESIGN"
      title="Architecture"
      lede="系统由一个 compute initializer、多个独立 Learner、可接管的单 leader Syncer、一个四表 SQLite authority 和 create-only tensor attempts 组成。"
      toc={toc}
      previous={{ href: "/user-guide", label: "User Guide" }}
      next={{ href: "/training-flow", label: "训练流程总览" }}
    >
      <section id="layers">
        <h2>层与职责</h2>
        <div className="layer-stack">
          <div><strong>Tools</strong><p>解析配置、compute-side 初始化、独立 PBS 提交、只读分析与终态清理。</p></div>
          <div><strong>Runtime</strong><p>Learner 三状态循环、Syncer staged grace、merge、capacity 和 terminal orchestration。</p></div>
          <div><strong>Storage</strong><p>四表 authority、规范路径、Safetensors codec、create-only publication 与 run initializer。</p></div>
          <div><strong>Protocol / Modeling</strong><p>数据游标、token accounting、tokens²/steps 权重和内外层优化器。</p></div>
        </div>
      </section>

      <section id="run-root">
        <h2>Run root</h2>
        <p>
          Initializer 在隐藏 sibling 中构造 <code>config.yaml</code>、<code>control/run.json</code>、
          <code>control/authority.sqlite3</code>、<code>globals/</code>、<code>updates/</code> 和 diagnostics 目录。
          所有初始对象和目录已持久化后，单次 rename 公开 final root。
        </p>
        <p>
          <CodeReference module="fs_diloco.storage.run_initializer" symbol="validate_run_root" />
          对初始运行做结构验证；Actor 使用 <code>load_runtime_run</code> 加载同一 config/run record，同时允许四张表已推进。
        </p>
      </section>

      <section id="learner">
        <h2>Learner path</h2>
        <p>
          Torch-free entrypoint 先消费 slot 的 pending launch，安装 fresh owner，再导入训练 runtime。
          Learner 只查询 current global、run phase、自己的 slot 与自己的 current-base contribution。
          完整 inner cycle 后先声明，再发布 tensor attempt，最后提交 publication metadata。
        </p>
        <Callout title="职责收窄" tone="success">
          <p>Learner 不能修改 global、其他 slot、capacity 状态或 terminal phase；这些限制由专用 authority role 与 SQL fence 同时实现。</p>
        </Callout>
      </section>

      <section id="syncer">
        <h2>Syncer path</h2>
        <p>
          Candidate 获取 owner/epoch lease 后才能执行 business write。正常循环只扫描 current-base contribution，
          达到 quorum 后执行 staged grace 并冻结候选，随后由 <code>MergeService</code> 计算和提交 G+1。
          Capacity service 只维护 slot 当前 pending request 与 run_state 的聚合节流状态，不保留历史队列。
        </p>
      </section>

      <section id="publication">
        <h2>Publication invariant</h2>
        <p>
          Tensor 文件总是先于 SQLite 引用发布。路径包含角色、base 或 target version、leader epoch/owner 和 UUID attempt，
          因此正常重试不覆盖已有对象。SQL commit 是唯一正式可见点；未引用 attempt 不能被采纳。
        </p>
        <p>
          Global commit 同时重新检查 open phase、leader fence、精确 base 和完整候选集，然后把
          <code>global_model</code> 推进到 G+1 并删除已消费的 base contribution。
        </p>
      </section>

      <section id="failure">
        <h2>故障边界</h2>
        <ul>
          <li>Initializer：只有 staging 或完整 final root，没有半发布 current root。</li>
          <li>Learner：声明、文件、publication 三个边界各自可恢复；旧 identity 的无引用 update 在 fence 且进程终止后在线清理。</li>
          <li>Syncer：旧 leader 被 epoch/lease transaction fence；未引用 global attempt 可稍后清理。</li>
          <li>PBS：qsub 不确定结果通过同一 request ID 的 live+historical 查询消歧，禁止盲目重试。</li>
          <li>Terminal：deadline 不能证明 Actor 已死；finalize 必须等所有 slot 有明确 resolution。</li>
        </ul>
      </section>
    </DocsPage>
  );
}
