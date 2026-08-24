import type { Metadata } from "next";
import { CodeReference } from "../../components/CodeReference";
import { Callout } from "../../components/Content";
import { DocsPage } from "../../components/DocsPage";
import { GlossaryTerm } from "../../components/GlossaryTerm";
import { TrainingFlowDiagram } from "../../components/TrainingFlowDiagram";

export const metadata: Metadata = {
  title: "训练流程总览",
  description: "从源码入口理解 FS-DiLoCo 的初始化、准入、训练、发布、合并和终态流程。",
};

const toc = [
  { id: "scope", label: "本组页面覆盖范围" },
  { id: "whole-flow", label: "完整流程" },
  { id: "state-owners", label: "状态由谁维护" },
  { id: "reading-path", label: "按问题继续阅读" },
  { id: "source-map", label: "源码入口索引" },
];

export default function TrainingFlowPage() {
  return (
    <DocsPage
      eyebrow="SOURCE WALKTHROUGH"
      title="训练流程总览"
      lede="本组页面沿当前源码的真实执行顺序解释 FS-DiLoCo：从创建运行目录开始，经过 Learner 本地训练和 Syncer 合并，最后进入可验证的终态。函数、类和关键变量均链接到同一 revision 的 Reference 页面。"
      toc={toc}
      previous={{ href: "/architecture", label: "Architecture" }}
      next={{ href: "/training-flow/normal", label: "正常训练" }}
    >
      <section id="scope">
        <h2>本组页面覆盖范围</h2>
        <p>
          FS-DiLoCo 把一次训练拆成多个独立进程。<GlossaryTerm id="learner">Learner</GlossaryTerm>
          负责读取数据和更新本地模型；<GlossaryTerm id="syncer">Syncer</GlossaryTerm>
          负责选择多个 Learner 的结果并生成新的全局模型。两类进程只通过共享文件系统和
          <GlossaryTerm id="authority">权威状态</GlossaryTerm>协作。
        </p>
        <div className="reading-cards">
          <a href="/training-flow/normal">
            <span>01 · NORMAL PATH</span>
            <h3>正常训练</h3>
            <p>按调用顺序解释初始化、准入、本地训练、发布、摄取、选择、合并和全局采纳。</p>
          </a>
          <a href="/training-flow/fault-tolerance">
            <span>02 · RECOVERY PATHS</span>
            <h3>故障与容错</h3>
            <p>解释启动中断、Learner 丢失、Syncer 切换、发布中断和调度器不确定状态。</p>
          </a>
          <a href="/training-flow/termination">
            <span>03 · TERMINAL PATH</span>
            <h3>停止与终态</h3>
            <p>解释关闭触发、drain、最后回执、硬崩溃上界、尾部合并和最终记账。</p>
          </a>
          <article>
            <span>04 · GLOSSARY</span>
            <h3>点击术语就地解释</h3>
            <p>正文中带下划线的术语会打开小型解释卡片，不会离开当前阅读位置。</p>
          </article>
        </div>
      </section>

      <section id="whole-flow">
        <h2>完整流程</h2>
        <TrainingFlowDiagram />
        <p>
          初始化阶段只创建可验证的运行目录、配置、描述符和 SQLite 数据库。
          全局版本 0 并不在初始化工具中生成；第一个获得
          <GlossaryTerm id="leader-lease">leader lease</GlossaryTerm> 的 Syncer 调用
          <CodeReference module="fs_diloco.runtime.syncer" symbol="_initialize_genesis" />
          后，版本 0 才成为已提交事实。
        </p>
        <p>
          此后每轮全局推进都遵循同一顺序：Learner 完成本地 cycle，发布
          <GlossaryTerm id="cycle-receipt">cycle receipt</GlossaryTerm> 和
          <GlossaryTerm id="proposal">proposal</GlossaryTerm>；Syncer 摄取元数据、选择一批
          proposal、读取参数文件、计算外层更新，再提交下一个全局版本。SQLite 事务提交是
          「版本已经存在」的判定点；<code>control/latest.json</code> 只是便于读取的可修复缓存。
        </p>
        <Callout title="为什么先发布文件，再提交数据库" tone="note">
          <p>
            模型参数通常远大于一行数据库记录。代码先计算文件的大小和 SHA-256，登记
            publication intent，再写入不可变文件，最后调用
            <CodeReference
              module="fs_diloco.storage.authority"
              owner="LeaderSession"
              symbol="commit_merge"
              kind="method"
            />
            。这样即使进程在中间退出，新 Syncer 也能区分「已提交版本」和「未完成文件」。
          </p>
        </Callout>
      </section>

      <section id="state-owners">
        <h2>状态由谁维护</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>状态</th><th>主要写入者</th><th>用途</th><th>是否权威</th></tr>
            </thead>
            <tbody>
              <tr>
                <td><code>updates/payloads/</code>、<code>updates/proposals/</code></td>
                <td>Learner</td>
                <td>保存本地参数和对应 proposal。</td>
                <td>文件不可变，但是否被接受由 authority 决定。</td>
              </tr>
              <tr>
                <td><code>updates/receipts/</code></td>
                <td>Learner</td>
                <td>保存数据游标、token 数和 receipt 哈希链。</td>
                <td>摄取后进入 authority，成为恢复依据。</td>
              </tr>
              <tr>
                <td><code>control/syncer_metadata.sqlite3</code></td>
                <td>当前 Syncer leader</td>
                <td>保存 lease、成员、选择、版本、token 去向和终态。</td>
                <td>是。</td>
              </tr>
              <tr>
                <td><code>weights/epochs/</code>、<code>optim/epochs/</code></td>
                <td>当前 Syncer leader</td>
                <td>保存全局模型参数和外层优化器状态。</td>
                <td>只有被已提交 version 行引用的对象才是检查点。</td>
              </tr>
              <tr>
                <td><code>control/latest.json</code> 和 epoch-scoped control</td>
                <td>当前 Syncer leader</td>
                <td>让 Learner 快速读取最新版本、drain 和 terminal。</td>
                <td>否；损坏或缺失时可以从 authority 重建。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section id="reading-path">
        <h2>按问题继续阅读</h2>
        <div className="question-paths">
          <a href="/training-flow/normal#learner-cycle">
            <strong>一个 batch 如何变成 proposal？</strong>
            <span>查看 Learner 本地 cycle 与 token 记账。</span>
          </a>
          <a href="/training-flow/normal#merge-commit">
            <strong>多个 proposal 如何变成全局版本？</strong>
            <span>查看选择、陈旧度权重、外层优化和两阶段发布。</span>
          </a>
          <a href="/training-flow/fault-tolerance#syncer-failure">
            <strong>Syncer 运行到一半退出会怎样？</strong>
            <span>查看 lease 失效、epoch 切换和 publication 对账。</span>
          </a>
          <a href="/training-flow/fault-tolerance#learner-failure">
            <strong>Learner 丢失后如何接着训练？</strong>
            <span>查看调度器证据、替换授权、stream epoch 和游标恢复。</span>
          </a>
          <a href="/training-flow/termination">
            <strong>为何停止不是直接杀掉所有进程？</strong>
            <span>查看 drain、最后回执和剩余 token 的明确去向。</span>
          </a>
          <div>
            <strong>某个术语不熟悉？</strong>
            <span>点击正文中的带下划线术语，阅读就地解释卡片。</span>
          </div>
        </div>
      </section>

      <section id="source-map">
        <h2>源码入口索引</h2>
        <div className="source-map-grid">
          <article>
            <span>BOOTSTRAP</span>
            <CodeReference module="fs_diloco.tools.init_run" symbol="initialize_run" />
            <p>创建或精确恢复一个与 run ID、配置 checksum 绑定的运行根目录。</p>
          </article>
          <article>
            <span>LEARNER ENTRY</span>
            <CodeReference module="fs_diloco.runtime.learner_entrypoint" symbol="main" />
            <p>在导入 Torch 前完成 descriptor 和 admission 校验。</p>
          </article>
          <article>
            <span>LEARNER LOOP</span>
            <CodeReference module="fs_diloco.runtime.learner" symbol="run_admitted_learner" />
            <p>执行本地训练、采纳全局版本并发布 cycle。</p>
          </article>
          <article>
            <span>SYNCER ENTRY</span>
            <CodeReference module="fs_diloco.runtime.syncer_entrypoint" symbol="main" />
            <p>申请 leader lease，启动续租线程和 fenced runtime。</p>
          </article>
          <article>
            <span>SYNCER LOOP</span>
            <CodeReference module="fs_diloco.runtime.syncer" symbol="run_fenced_syncer" />
            <p>组合准入、摄取、合并、容量、维护与终态服务。</p>
          </article>
          <article>
            <span>MERGE</span>
            <CodeReference
              module="fs_diloco.runtime.services.merge"
              owner="MergeService"
              symbol="merge_once"
              kind="method"
            />
            <p>完成一次选择、计算、不可变发布和权威提交。</p>
          </article>
        </div>
      </section>
    </DocsPage>
  );
}
