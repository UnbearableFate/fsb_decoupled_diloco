import type { Metadata } from "next";
import { CodeReference } from "../../../components/CodeReference";
import { Callout } from "../../../components/Content";
import { DocsPage } from "../../../components/DocsPage";
import { GlossaryTerm } from "../../../components/GlossaryTerm";
import { RecoveryFlowDiagram } from "../../../components/TrainingFlowDiagram";

export const metadata: Metadata = {
  title: "故障与容错：源码恢复路径",
  description: "解释 FS-DiLoCo 对初始化中断、Learner 丢失、Syncer 失效、发布中断和 PBS 不确定状态的处理。",
};

const toc = [
  { id: "principle", label: "容错的共同原则" },
  { id: "bootstrap-failure", label: "初始化中断" },
  { id: "learner-failure", label: "Learner 丢失与替换" },
  { id: "syncer-failure", label: "Syncer 失效与接管" },
  { id: "publication-failure", label: "发布和合并中断" },
  { id: "filesystem-failure", label: "文件延迟、损坏或替换" },
  { id: "scheduler-uncertainty", label: "PBS 状态不确定" },
  { id: "sqlite-contention", label: "SQLite 短时争用" },
  { id: "operator-checklist", label: "排查顺序" },
];

export default function FaultTolerancePage() {
  return (
    <DocsPage
      eyebrow="RECOVERY PATHS"
      title="故障与容错：源码恢复路径"
      lede="FS-DiLoCo 不尝试隐藏故障。代码先限制过期进程能写什么，再从已提交事实恢复，并把无法自动判断的情况转成需要证据的人工状态。"
      toc={toc}
      previous={{ href: "/training-flow/normal", label: "正常训练" }}
      next={{ href: "/training-flow/termination", label: "停止与终态" }}
    >
      <section id="principle">
        <h2>容错的共同原则</h2>
        <RecoveryFlowDiagram />
        <p>
          恢复逻辑只信任三类事实：不可变运行身份、SQLite 中已经提交的状态，以及经过大小和 SHA-256 校验的不可变文件。
          固定路径 pointer、heartbeat 和 latest 用于提高读取速度，但不单独决定权威状态。
        </p>
        <div className="invariant-grid">
          <article><span>R-01</span><h3>失败关闭</h3><p>身份、格式或内容不完整时停止处理，不猜测缺失字段。</p></article>
          <article><span>R-02</span><h3>过期写入隔离</h3><p>leader token 和 contributor fence 让旧进程的后续命令失效。</p></article>
          <article><span>R-03</span><h3>精确重放</h3><p>相同 command ID 只能重放完全相同的请求。</p></article>
          <article><span>R-04</span><h3>证据优先</h3><p>无法证明 PBS 作业已结束时，不自动启动替换实例。</p></article>
        </div>
      </section>

      <section id="bootstrap-failure">
        <h2>初始化中断</h2>
        <p><strong>可观察现象：</strong>最终运行目录不存在、只有部分目录，或存在同名 staging 和 identity reservation。</p>
        <p>
          <CodeReference module="fs_diloco.tools.init_run" symbol="initialize_run" />
          首先检查最终目录是否具有可验证的 <code>.complete</code>。完整运行会被精确复用；未完成运行只能在
          <CodeReference module="fs_diloco.storage.run_initializer" symbol="find_reserved_staging" />
          找到与 run、源码和配置完全一致的预留时继续。
        </p>
        <div className="fault-outcomes">
          <article><span>中断在 identity reservation 前</span><p>没有所有权证据；下次初始化创建新的 staging。</p></article>
          <article><span>中断在 reservation 后</span><p>下次初始化验证 <code>.identity</code>，从同一 staging 继续发布。</p></article>
          <article><span>中断在部分 hard link 后</span><p>按 manifest 检查已发布 inode，补齐缺失对象，不覆盖不同内容。</p></article>
          <article><span>中断在 <code>.complete</code> 后</span><p>运行已可见；清理残留 staging，但不重建运行。</p></article>
        </div>
        <Callout title="不要手工补写 .complete" tone="warning">
          <p>
            <code>.complete</code> 是最后的发布标记。手工创建会绕过 manifest、inode、权限和协议身份校验，
            可能让 Actor 接受一个缺文件的运行目录。
          </p>
        </Callout>
      </section>

      <section id="learner-failure">
        <h2>Learner 丢失与替换</h2>
        <p>
          Dynamic capacity 不是根据单次 heartbeat 缺失立即替换。
          <CodeReference
            module="fs_diloco.runtime.services.dynamic_capacity"
            owner="DynamicCapacityService"
            symbol="_confirmed_lost_instance"
            kind="method"
          />
          先要求当前 instance 长时间没有 authority 进度，再检查 live 和 historical PBS 状态；只有调度器证据表明作业已经结束，才把它视为确认丢失。
        </p>
        <ol className="source-steps">
          <li><span>2.1</span><div><strong>记录容量观察。</strong><p><code>tick()</code> 保存 productive instance 数、保留的 launch 容量、目标 contributor 数和当前全局版本。</p></div></li>
          <li><span>2.2</span><div><strong>持久化替换授权。</strong><p><code>plan_launch_request()</code> 绑定目标 stream、旧 instance、预期 PBS job ID、预算和过期时间。</p></div></li>
          <li><span>2.3</span><div><strong>提交新 PBS 作业。</strong><p>状态先进入 <code>submitting</code>，收到明确 job ID 后才进入 <code>submitted</code>。</p></div></li>
          <li><span>2.4</span><div><strong>签发新的 contributor fence。</strong><p><code>admit_incarnation()</code> 验证 launch request 后退休旧 instance，并把 <code>stream_epoch</code> 加一。</p></div></li>
          <li><span>2.5</span><div><strong>从 authority 进度恢复。</strong><p>新 Learner 取得下一 cycle 序号、上一 receipt ID 与 SHA-256、上一 update ID 和精确数据游标。</p></div></li>
        </ol>
        <p>
          恢复位置由
          <CodeReference module="fs_diloco.runtime.syncer" symbol="_resume_from_progress" />
          构造。新实例不恢复旧进程内存中的模型或 optimizer；它加载当前全局检查点，并从已摄取的 stream
          游标继续。旧实例即使重新运行，其旧 <GlossaryTerm id="fence">fence</GlossaryTerm> 也无法提交新 receipt 或 proposal。
        </p>
      </section>

      <section id="syncer-failure">
        <h2>Syncer 失效与接管</h2>
        <p><strong>可观察现象：</strong>heartbeat 停止、candidate 抛出异常、全局版本不再推进，或新 candidate 正在等待 lease。</p>
        <p>
          <CodeReference
            module="fs_diloco.runtime.syncer_entrypoint"
            symbol="_LeaseRenewer"
            kind="class"
          />
          在后台续租。不可恢复的续租错误由 <code>raise_if_failed()</code> 传回主循环；candidate 随后尝试发布 error control，并调用
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderAuthority"
            symbol="fail_leader"
            kind="method"
          />
          把当前 token 标为失败。
        </p>
        <div className="failover-timeline">
          <div><span>OLD EPOCH</span><p>旧 Syncer 停止续租或被标记失败。</p></div>
          <b aria-hidden="true">→</b>
          <div><span>SAFE EXPIRY</span><p>新 candidate 等待 lease 到期并覆盖最大时钟偏差。</p></div>
          <b aria-hidden="true">→</b>
          <div><span>NEW EPOCH</span><p><code>acquire_leader()</code> 返回新的 epoch 与 owner ID。</p></div>
          <b aria-hidden="true">→</b>
          <div><span>RECONCILE</span><p>对账旧 epoch 的 selection、publication 和控制缓存。</p></div>
          <b aria-hidden="true">→</b>
          <div><span>RESUME</span><p>加载 latest committed 权重和 outer state，继续主循环。</p></div>
        </div>
        <p>
          旧 Syncer 的 token 在新 epoch 生效后无法通过
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderAuthority"
            symbol="_verify_token"
            kind="method"
          />
          。这条检查位于每个 fenced command 的数据库事务边界内，不依赖旧进程是否已经真正退出。
        </p>
      </section>

      <section id="publication-failure">
        <h2>发布和合并中断</h2>
        <p>
          <CodeReference
            module="fs_diloco.runtime.services.merge"
            owner="MergeService"
            symbol="merge_once"
            kind="method"
          />
          把一次合并分成 selected、prepared、文件发布和 committed。不同中断点有不同恢复结果：
        </p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>中断位置</th><th>权威状态</th><th>接管处理</th></tr></thead>
            <tbody>
              <tr><td>选择完成，尚未 prepare</td><td>batch 为 <code>selected</code></td><td>同 epoch 的计算错误调用 <code>abandon_unprepared_batch()</code>；新 epoch 的 <code>reconcile_merge_attempts()</code> 释放合法 proposal。</td></tr>
              <tr><td>prepare 后，文件未全部写完</td><td>publication 为 <code>prepared</code></td><td>新 epoch 把 intent 标为 abandoned/orphan；不创建全局版本。</td></tr>
              <tr><td>文件已写，commit 前退出</td><td>文件存在，但没有 version 行</td><td>文件仍是 orphan；超过 lease-safe grace 后由维护服务认领和删除。</td></tr>
              <tr><td>数据库 commit 后，latest 缓存前退出</td><td>version 已 committed</td><td>新 Syncer 加载 committed version，并重新发布 latest control。</td></tr>
              <tr><td>commit 时成员 fence 改变</td><td>返回 <code>MergeFenceConflict</code></td><td>失效 update 被 dropped，仍合法的 update 回到 pending；MergeService 重新加载最新全局状态。</td></tr>
            </tbody>
          </table>
        </div>
        <p>
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderSession"
            symbol="reconcile_merge_attempts"
            kind="method"
          />
          只处理前任 epoch 的未完成状态。当前 epoch 的 active publication 不会被维护线程误当成垃圾。
        </p>
      </section>

      <section id="filesystem-failure">
        <h2>文件延迟、损坏或名称替换</h2>
        <p>
          共享文件系统可能让目录项稍后才可见。Admission 读取路径中的
          <CodeReference module="fs_diloco.storage.admission" symbol="read_admission_response" />
          允许 durable disposition 已存在、当前 epoch control 尚未可见的短暂窗口；它会继续等待，而不是把一次可见性延迟判成永久拒绝。
        </p>
        <p>
          对大对象，
          <CodeReference module="fs_diloco.storage.object_store" symbol="read_verified_artifact_bytes" />
          使用不跟随符号链接的只读文件描述符，检查普通文件、只读权限、预期大小、读取前后 inode 身份和 SHA-256。
          文件在读取期间被换名、改写、替换为 FIFO 或链接时，读取失败，不把内容送入合并。
        </p>
        <p>
          proposal payload 校验失败时，MergeService 记录该 update ID，放弃尚未 prepare 的 batch，
          并让 authority 把坏 update 置为 dropped。其他仍合法的 proposal 可以回到 pending，等待下一次选择。
        </p>
      </section>

      <section id="scheduler-uncertainty">
        <h2>PBS 状态不确定</h2>
        <p>
          <code>qsub</code> 可能已经接受作业，但调用方没有收到 job ID。此时自动重试可能启动两个实例。
          <CodeReference
            module="fs_diloco.runtime.services.dynamic_capacity"
            owner="DynamicCapacityService"
            symbol="_reconcile_launches"
            kind="method"
          />
          先把 request 记为 <code>submission_unknown</code>，再按 launch request ID 查询 live 和 historical PBS 记录。
        </p>
        <div className="state-path">
          <code>planned</code><span>→</span><code>submitting</code><span>→</span>
          <code>submitted / submission_unknown</code><span>→</span>
          <code>started / terminal_uncertain</code><span>→</span>
          <code>admitted / failed / expired / manual_review</code>
        </div>
        <p>
          超过 <code>scheduler_uncertainty_timeout_seconds</code> 仍没有可靠结论时，状态进入
          <code>manual_review</code>。实施人员应先保存 <code>qstat</code> 证据，再通过
          <CodeReference module="fs_diloco.tools.resolve_scheduler_uncertainty" symbol="main" />
          生成 expected-state 绑定的 operator request。当前 leader 摄取请求后才修改 authority；不要直接编辑 SQLite。
        </p>
      </section>

      <section id="sqlite-contention">
        <h2>SQLite 短时争用</h2>
        <p>
          主 Syncer、lease renewer 和只读检查会同时访问同一个 SQLite 文件。
          <CodeReference module="fs_diloco.storage.authority" symbol="is_retryable_sqlite_contention" />
          只把 SQLite 的 busy/locked 情况分类为可重试争用。续租线程以短间隔重试；其他 schema、身份或 I/O 错误继续向上抛出。
        </p>
        <Callout title="可重试不等于忽略" tone="note">
          <p>
            重试只覆盖短时 writer collision。lease renewer 若持续失败，错误会传回主线程并终止当前 candidate，
            让新的 candidate 按完整 failover 流程接管。
          </p>
        </Callout>
      </section>

      <section id="operator-checklist">
        <h2>排查顺序</h2>
        <ol className="diagnostic-checklist">
          <li><strong>确认运行身份。</strong><p>核对 <code>run_id</code>、descriptor SHA-256、Git commit、source fingerprint 和 resolved config 路径。</p></li>
          <li><strong>读取 authority。</strong><p>确认 controller state、latest committed version、current leader epoch、current contributor fences 和 launch request 状态。</p></li>
          <li><strong>读取控制发布。</strong><p>比较 heartbeat、latest、drain 或 terminal 的 epoch 与 owner；缓存不一致时以 authority 为准。</p></li>
          <li><strong>保存外部证据。</strong><p>涉及 PBS 时保存 live 与 historical 查询结果；涉及文件时保存路径、大小、权限和摘要，不要先删除对象。</p></li>
          <li><strong>只执行受限恢复动作。</strong><p>等待自动接管；只有 scheduler uncertainty 需要人工裁决时才发布 operator request。</p></li>
          <li><strong>验证连续性。</strong><p>检查全局版本没有跳号，replacement 的 receipt 链和数据游标连续，token ledger 保持平衡。</p></li>
        </ol>
      </section>
    </DocsPage>
  );
}
