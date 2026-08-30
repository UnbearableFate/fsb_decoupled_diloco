import type { Metadata } from "next";
import { ArchitectureFlow } from "../../components/ArchitectureFlow";
import { CodeReference } from "../../components/CodeReference";
import { Callout, StatStrip } from "../../components/Content";
import { DocsPage } from "../../components/DocsPage";

export const metadata: Metadata = {
  title: "Overview",
  description: "了解 FS-DiLoCo 的当前四表架构、系统角色与文档路径。",
};

const toc = [
  { id: "what-it-is", label: "项目是什么" },
  { id: "current-scope", label: "当前支持范围" },
  { id: "roles", label: "系统角色" },
  { id: "choose-path", label: "选择阅读路径" },
];

export default function OverviewPage() {
  return (
    <DocsPage
      eyebrow="START HERE"
      title="Overview"
      lede="FS-DiLoCo 是面向 Miyabi 共享文件系统的 Decoupled DiLoCo 研究原型。当前实现只有一种运行目录、四张 authority 表和一条正常 merge/terminal 路径。"
      toc={toc}
      next={{ href: "/getting-started", label: "Getting Started" }}
    >
      <section id="what-it-is">
        <h2>项目是什么</h2>
        <p>
          多个独立 Learner 执行本地训练，并把完整参数向量作为 current-base contribution 发布。
          一个持有有效 leader lease 的 Syncer 执行 staged grace、候选冻结、加权合并、外层优化和 G→G+1 提交。
          达到配置 K 后，同一个 leader-fenced authority 驱动 preclosing、draining 和 finalize。
        </p>
        <StatStrip
          items={[
            { value: "4 tables", label: "完整 authority" },
            { value: "1 base", label: "每轮候选范围" },
            { value: "1 horizon", label: "唯一完成条件 K" },
          ]}
        />
        <ArchitectureFlow />
      </section>

      <section id="current-scope">
        <h2>当前支持范围</h2>
        <div className="feature-grid">
          <article><span>01</span><h3>Compute-side 初始化</h3><p>原子发布 config、run record、四表初始行、slot、genesis weights 和 outer state。</p></article>
          <article><span>02</span><h3>固定 stream pool</h3><p>每个 slot 同时最多一个 current owner 和一个 pending launch；replacement 先 fence 旧 owner。</p></article>
          <article><span>03</span><h3>Current-base merge</h3><p>候选只来自精确 G，权重固定为 tokens²/steps，没有 staleness 或历史回退。</p></article>
          <article><span>04</span><h3>PBS uncertainty</h3><p>同一 request ID 的 live+historical 查询消歧；没有唯一证据时禁止再次 qsub。</p></article>
          <article><span>05</span><h3>Finalized metrics</h3><p>正式时间与 loss 指标由 finalize transaction 直接写入 run_state，分析只复制。</p></article>
        </div>
        <Callout title="Current design only" tone="note">
          <p>旧运行目录、旧表、旧动态 JSON 和旧配置字段不受支持，也没有 compatibility reader。</p>
        </Callout>
      </section>

      <section id="roles">
        <h2>系统角色</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>角色</th><th>主要职责</th><th>允许写入</th></tr></thead>
            <tbody>
              <tr><td><strong>Initializer</strong></td><td>解析配置、准备真实数据、构造模型与 genesis，并发布 final root。</td><td>新的 run root 与四表初始状态。</td></tr>
              <tr><td><strong>Learner</strong></td><td>消费 pending launch、训练完整 cycle、声明并发布 contribution、写终态 ack。</td><td>自己的 slot 进度和自己的 current-base 行。</td></tr>
              <tr><td><strong>Syncer</strong></td><td>获取/续租 leader fence，合并、capacity reconcile、关闭与 finalize。</td><td>leader-fenced global、run_state、slot 和 contribution transition。</td></tr>
              <tr><td><strong>Analysis / cleanup</strong></td><td>Query-only 读取；终态静止后删除无引用 attempt。</td><td>仅 diagnostics manifest 和明确候选文件。</td></tr>
            </tbody>
          </table>
        </div>
        <p className="source-note">
          查看 Reference：
          <CodeReference module="fs_diloco.runtime.learner_entrypoint" symbol="main">Learner registration</CodeReference>
          <span>·</span>
          <CodeReference module="fs_diloco.runtime.syncer_entrypoint" symbol="main">Syncer entrypoint</CodeReference>
          <span>·</span>
          <CodeReference module="fs_diloco.tools.init_run" symbol="initialize_run">Run initialization</CodeReference>
        </p>
      </section>

      <section id="choose-path">
        <h2>选择阅读路径</h2>
        <div className="link-panels">
          <a href="/getting-started"><small>首次运行</small><strong>预览、compute 初始化、提交与验证</strong><span>Getting Started →</span></a>
          <a href="/concepts"><small>理解协议</small><strong>掌握四表、slot、contribution 与 fence</strong><span>Concepts →</span></a>
          <a href="/user-guide"><small>日常操作</small><strong>配置 PBS 运行、恢复、观测与清理</strong><span>User Guide →</span></a>
          <a href="/training-flow"><small>沿源码阅读</small><strong>逐函数理解正常训练、容错和终态</strong><span>训练流程总览 →</span></a>
          <a href="/reference"><small>查精确信息</small><strong>查询 CLI、配置、API 与 current 路径</strong><span>Reference →</span></a>
        </div>
      </section>
    </DocsPage>
  );
}
