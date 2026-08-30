import type { Metadata } from "next";
import { CodeReference } from "../../components/CodeReference";
import { Callout, CodeBlock } from "../../components/Content";
import { DocsPage } from "../../components/DocsPage";

export const metadata: Metadata = {
  title: "User Guide",
  description: "配置、运行、观测、恢复和安全清理 FS-DiLoCo 运行。",
};

const toc = [
  { id: "configuration-workflow", label: "配置工作流" },
  { id: "launch-topologies", label: "启动拓扑" },
  { id: "observe", label: "观测运行" },
  { id: "operator-actions", label: "Operator 操作" },
  { id: "recovery", label: "故障与恢复" },
  { id: "cleanup", label: "完成后清理" },
];

const manualClose = `python -m fs_diloco.tools.request_terminal_close \\
  --shared-root /path/to/run \\
  --reason "operator confirmed post-horizon close"`;

const cleanup = `# 1. 只生成删除清单
python -m fs_diloco.tools.clean_run \\
  --run-root /path/to/completed/run

# 2. 人工核对清单后执行，并把结果写到报告目录
python -m fs_diloco.tools.clean_run \\
  --run-root /path/to/completed/run \\
  --execute \\
  --manifest /path/to/completed/run/diagnostics/cleanup-manifest.json`;

export default function UserGuidePage() {
  return (
    <DocsPage
      eyebrow="OPERATE"
      title="User Guide"
      lede="本章面向运行实施人员：如何调整当前配置、选择启动拓扑、读取权威状态、处理受限恢复动作，并在证据保存后清理大对象。"
      toc={toc}
      previous={{ href: "/concepts", label: "Concepts" }}
      next={{ href: "/architecture", label: "Architecture" }}
    >
      <section id="configuration-workflow">
        <h2>配置工作流</h2>
        <ol className="steps">
          <li>
            <span>1</span>
            <div>
              <strong>从最接近目标的当前配置复制。</strong>
              <p>
                功能路径使用 <code>full_protocol_functional.yaml</code>；正式固定容量路径使用
                <code>full_protocol.yaml</code>；plan04 容量恢复实验使用
                <code>do_experiments/full_protocol/experiment04/experiment.yaml</code>。
              </p>
            </div>
          </li>
          <li>
            <span>2</span>
            <div>
              <strong>只修改一个明确的实验维度。</strong>
              <p>
                模型、数据、训练预算、quorum、外层优化器和容量策略会共同改变运行语义。
                不要把不相关变更放进同一配置。
              </p>
            </div>
          </li>
          <li>
            <span>3</span>
            <div>
              <strong>在创建运行根目录前完成解析。</strong>
              <p>
                <code>load_config()</code> 验证纯 YAML；<code>resolve_config()</code>
                还会解析 run ID、shared root 和绝对全局 data cache root。正式 launcher 必须显式传入 project root。
              </p>
            </div>
          </li>
          <li>
            <span>4</span>
            <div>
              <strong>把 resolved config 视为运行契约。</strong>
              <p>
                初始化后，Learner 和 Syncer 只能使用 run 根目录中的
                <code>config.yaml</code>。不要原地编辑运行配置。
              </p>
            </div>
          </li>
        </ol>
        <Callout title="严格字段集合" tone="note">
          <p>
            解析器拒绝未知顶层段和未知字段。Membership 只保留固定 stream pool、bootstrap instance 数量和
            <code>heartbeat_dead_after_seconds</code> 这一条 owner liveness 边界。
            <code>scaling.enabled=false</code> 使用固定容量；启用 scaling 时，所有 launch budget、调度器和 walltime 约束必须同时成立。
          </p>
        </Callout>
      </section>

      <section id="launch-topologies">
        <h2>启动拓扑</h2>
        <h3>独立 PBS actor</h3>
        <p>
          推荐入口是 <code>fs_diloco.tools.launch_independent_run</code>。它先提交一个
          Syncer job，再按 bootstrap slot 逐个提交 Learner scalar job。此入口不使用 job array。
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>检查项</th>
                <th>提交前要求</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>PBS 语法</td>
                <td><code>bash -n scripts/miyabi/agent/*.pbs</code> 成功。</td>
              </tr>
              <tr>
                <td>账户</td>
                <td>每个 <code>#PBS -W group_list=...</code> 使用有效 literal group ID。</td>
              </tr>
              <tr>
                <td>队列</td>
                <td>Launcher 的 <code>--actor-queue</code> 与当前资源策略一致。</td>
              </tr>
              <tr>
                <td>Walltime</td>
                <td>根据工作量估计，至少 10 分钟，并保留启动与退出余量。</td>
              </tr>
              <tr>
                <td>日志</td>
                <td><code>--log-root</code> 是新的绝对目录，且有足够空间。</td>
              </tr>
              <tr>
                <td>全局数据 cache</td>
                <td><code>data.cache_dir</code> 位于共享 <code>/work</code>，路径无符号链接，并已检查字节与文件数 quota。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section id="observe">
        <h2>观测运行</h2>
        <p>按证据价值从高到低读取状态，不要只根据进程退出码判断成功。</p>
        <div className="definition-list wide">
          <div>
            <code>control/authority.sqlite3</code>
            <p>全局版本、运行阶段与 lease、Learner slot 和 contribution 的唯一权威状态。</p>
          </div>
          <div>
            <code>control/run.json</code>
            <p>不可变 run ID、authority 相对路径、原始命令行与推断参数。</p>
          </div>
          <div>
            <code>metrics/&lt;actor&gt;/...</code>
            <p>按 actor attempt 写入的 JSONL 运行事件。</p>
          </div>
        </div>
        <p>
          快速检查使用 <code>python -m fs_diloco.tools.analysis SHARED_ROOT</code>。
          需要硬断言时附加 <code>--expected-learners</code>、
          <code>--expected-global-steps</code> 和 <code>--require-terminal</code>。
        </p>
      </section>

      <section id="operator-actions">
        <h2>Operator 操作</h2>
        <h3>处理 scheduler uncertainty</h3>
        <p>
          Dynamic capacity service 使用同一 request ID 查询 live 与 historical PBS 视图。
          无法证明唯一结果时保持 <code>uncertain</code> 或 <code>manual_review</code>；不要重复 qsub。
          操作员条件更新必须绑定当前 slot 的 request ID、revision 和 expected state。
        </p>
        <h3>请求 post-horizon close</h3>
        <p>
          仅当 <code>global_model.version</code> 已等于配置的 K 时执行。命令获取正常 leader fence，
          并调用与活动 Syncer 相同的 preclosing transaction。
        </p>
        <CodeBlock label="Shell">{manualClose}</CodeBlock>
      </section>

      <section id="recovery">
        <h2>故障与恢复</h2>
        <div className="scenario-list">
          <article>
            <span>SYNCER</span>
            <h3>Leader 退出或 lease 失效</h3>
            <p>
              新候选等待旧 lease 穿过安全边界后获取新 epoch。启动时恢复最后一个 committed
              outer state，并处置未完成 publication。旧 owner 的后续写入被 fence 拒绝。
            </p>
          </article>
          <article>
            <span>LEARNER CAPACITY</span>
            <h3>实例丢失并需要替换</h3>
            <p>
              Capacity service 先持久化观测和 launch request，再由调度器提交新实例。
              Replacement 注册必须绑定旧 instance、目标 stream 和 launch request。
            </p>
          </article>
          <article>
            <span>SCHEDULER</span>
            <h3>PBS 提交结果不确定</h3>
            <p>
              保存 live 与 historical <code>qstat</code> 结果。无唯一结果时保持
              <code>uncertain</code> 或 <code>manual_review</code>；不要重复提交，也不要直接改数据库。
            </p>
          </article>
          <article>
            <span>DATA CACHE</span>
            <h3>完成制品损坏</h3>
            <p>
              Learner 只读并立即失败。预处理输入必须保持与 resolved 路径和 Safetensors header 契约一致；
              不一致时停止运行，不原地修复或覆盖。
            </p>
          </article>
          <article>
            <span>TERMINAL</span>
            <h3>进入 drain</h3>
            <p>
              Learner 停止训练并把终态结果直接写入自己的 slot；Syncer 等待可见性 grace，
              解决所有 slot 后把最终指标直接写入 <code>run_state</code>。关闭期间不会合并或提交新 global。
            </p>
          </article>
        </div>
        <Callout title="停止条件" tone="warning">
          <p>
            无法确认运行是否仍在排队、活跃或可恢复时，不要发布替换、取消或清理请求。
            先保存现场证据并停止操作，直到 owner、run ID、leader epoch 与 PBS job 状态一致。
          </p>
        </Callout>
        <p>
          每种恢复路径的判定条件、authority 状态和源码入口见
          <a href="/training-flow/fault-tolerance">故障与容错：源码恢复路径</a>；关闭期间的 drain、
          hard-crash 证据和 finalization 见
          <a href="/training-flow/termination">停止与终态：源码执行路径</a>。
        </p>
      </section>

      <section id="cleanup">
        <h2>完成后清理</h2>
        <p>
          清理工具只接受 <code>finalized</code> 或 <code>error</code>、leader lease 为空且所有相关 PBS job
          已明确结束的 current 运行。默认只输出 inventory，不删除文件。
        </p>
        <CodeBlock label="Shell">{cleanup}</CodeBlock>
        <p>执行前至少保存：</p>
        <ul>
          <li>精确命令、<code>config.yaml</code> 与 <code>control/run.json</code>。</li>
          <li>run ID、PBS job ID、四表终态与 finalized 指标。</li>
          <li>失败时的完整错误证据，或成功时的最小代表性证据。</li>
          <li>删除范围、文件数、字节数、可恢复性和 manifest 路径。</li>
        </ul>
        <p>
          不要清理活跃、排队、可恢复或 ownership 不明确的运行；不要删除当前恢复所需的
          database、checkpoint、源码、配置或未处置失败证据。Run terminal 和 generic cleanup 不删除外部
          预处理数据；当前设计不提供跨 run 自动引用计数或自动 GC。
        </p>
        <p>
          清理边界以
          <CodeReference module="fs_diloco.tools.clean_run" symbol="build_cleanup_plan" />
          和 <CodeReference module="fs_diloco.tools.clean_run" symbol="execute_cleanup" /> 为准。
        </p>
      </section>
    </DocsPage>
  );
}
