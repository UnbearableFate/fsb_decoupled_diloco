import type { Metadata } from "next";
import { CodeReference } from "../../../components/CodeReference";
import { Callout, CodeBlock } from "../../../components/Content";
import { DocsPage } from "../../../components/DocsPage";
import { GlossaryTerm } from "../../../components/GlossaryTerm";

export const metadata: Metadata = {
  title: "正常训练：源码执行路径",
  description: "逐函数解释 FS-DiLoCo 从初始化到全局版本提交和 Learner 采纳的正常训练流程。",
};

const toc = [
  { id: "bootstrap", label: "1. 初始化运行" },
  { id: "leader-genesis", label: "2. Leader、数据制品与版本 0" },
  { id: "admission", label: "3. Learner 准入完成" },
  { id: "learner-cycle", label: "4. Learner 本地 cycle" },
  { id: "publication", label: "5. 发布 receipt 与 proposal" },
  { id: "ingestion", label: "6. Syncer 摄取" },
  { id: "merge-commit", label: "7. 选择、合并与提交" },
  { id: "adoption", label: "8. Learner 采纳全局版本" },
  { id: "normal-invariants", label: "正常路径不变量" },
];

const mergeMath = `staleness_i = max(0, current_version - base_version_i)
raw_weight_i = effective_tokens_i / (1 + lambda * staleness_i)
weight_i = raw_weight_i / sum(raw_weight)
p_bar = sum(weight_i * local_params_i)
outer_gradient = theta_current - p_bar
theta_next, outer_state_next = outer_optimizer_step(...)`;

export default function NormalTrainingPage() {
  return (
    <DocsPage
      eyebrow="NORMAL PATH"
      title="正常训练：源码执行路径"
      lede="本页按进程真正执行的顺序展开一轮正常训练。每个阶段都列出输入、关键调用、写入结果和下一阶段读取的证据。"
      toc={toc}
      previous={{ href: "/training-flow", label: "训练流程总览" }}
      next={{ href: "/training-flow/fault-tolerance", label: "故障与容错" }}
    >
      <section id="bootstrap">
        <h2>1. 初始化运行</h2>
        <p>
          <CodeReference module="fs_diloco.core.config" symbol="resolve_config" />
          读取 YAML，并补全 <code>run_id</code>、绝对 <code>shared_root</code> 和绝对、无符号链接的
          <code>data.cache_dir</code>。Git 工作区状态不属于运行启动条件。
        </p>
        <ol className="source-steps">
          <li>
            <span>1.1</span>
            <div>
              <strong>检查配置结构和跨字段限制。</strong>
              <p>
                <CodeReference
                  module="fs_diloco.core.config"
                  owner="Config"
                  symbol="validate"
                  kind="method"
                />
                拒绝未知字段、无效 quorum、不可达停止条件和不完整的 scaling 配置。
              </p>
            </div>
          </li>
          <li>
            <span>1.2</span>
            <div>
              <strong>在 staging 目录构造完整运行。</strong>
              <p>
                <CodeReference module="fs_diloco.tools.init_run" symbol="_populate_staging" />
                写入 resolved config、最小 run descriptor、artifact policy、SQLite schema 和
                <code>.complete</code> 发布标记。
              </p>
            </div>
          </li>
          <li>
            <span>1.3</span>
            <div>
              <strong>无替换发布运行根目录。</strong>
              <p>
                <CodeReference module="fs_diloco.storage.run_initializer" symbol="publish_staged_run" />
                将完整 staging 目录一次性重命名到最终路径；目标已存在时直接拒绝覆盖。
              </p>
            </div>
          </li>
        </ol>
        <Callout title="此时还没有全局模型版本" tone="warning">
          <p>
            初始化工具建立运行契约和空的 authority。全局版本 0 由第一个 Syncer 在获得 leader
            lease 后创建。把「运行根目录已完成」和「模型检查点已提交」分开，可以避免没有写入权限的
            initializer 参与训练状态提交。
          </p>
        </Callout>
      </section>

      <section id="leader-genesis">
        <h2>2. Leader、数据制品与版本 0</h2>
        <p>
          <CodeReference module="fs_diloco.runtime.syncer_entrypoint" symbol="main" />
          先调用
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderAuthority"
            symbol="acquire_leader"
            kind="method"
          />
          。成功后得到包含 <code>run_id</code>、<code>epoch</code>、<code>owner_id</code> 和安全到期时间的
          <GlossaryTerm id="fence">leader token</GlossaryTerm>。随后启动
          <CodeReference
            module="fs_diloco.runtime.syncer_entrypoint"
            symbol="_LeaseRenewer"
            kind="class"
          />
          ，在独立 SQLite 连接上续租并发布 heartbeat。取得 lease 后，Syncer 先执行由
          <code>membership.syncer_initial_admission_overlap_seconds</code> 限定的初始准入扫描。这个
          2.5 秒实验窗口只用于让已准入 Learner 的模型加载与后续启动工作重叠，不是九 rank 屏障，也不要求 8 个 Learner 全部到齐。
        </p>
        <p>
          进入
          <CodeReference module="fs_diloco.runtime.syncer" symbol="run_fenced_syncer" />
          后，Syncer 首先调用
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderSession"
            symbol="reconcile_merge_attempts"
            kind="method"
          />
          处理前一 epoch 留下的未完成选择和 publication。对于真实数据，Syncer 随后计算唯一配方并调用
          <CodeReference module="fs_diloco.storage.data_artifact" symbol="prepare_data_artifact" />。
          有效 cache hit 在 tokenizer 和 <code>load_dataset</code> 之前返回；cold miss 由当前 leader 在
          per-recipe 文件锁下构建 <code>blocks.safetensors</code>，最后发布 <code>manifest.json</code>。
        </p>
        <p>
          制品验证完成后，Syncer 以 create-only 方式发布
          <CodeReference module="fs_diloco.storage.data_artifact" symbol="publish_data_artifact_binding" />
          对应的 <code>control/data_artifact.json</code>。只有重新确认 lease 和 renewer 健康后，Syncer 才调用
          <CodeReference module="fs_diloco.runtime.syncer" symbol="_initialize_genesis" />
          加载模型、建立参数索引、初始化外层优化器，并用
          <code>prepare_publication → immutable files → commit_merge</code> 协议提交版本 0，随后执行
          <code>publish_latest</code>。因此实际顺序是「leader → bounded initial admission overlap → cache
          lookup/build → data binding → genesis → publish_latest → late admission/main loop」。
        </p>
      </section>

      <section id="admission">
        <h2>3. Learner 准入完成</h2>
        <p>
          Learner 从
          <CodeReference module="fs_diloco.runtime.learner_entrypoint" symbol="main" />
          启动。这个模块故意不导入 Torch：它先校验运行描述符和 resolved config，再要求启动参数恰好属于
          bootstrap slot 或 launch request 两种授权之一。
        </p>
        <div className="call-chain">
          <div>
            <span>LEARNER</span>
            <CodeReference
              module="fs_diloco.storage.admission"
              symbol="publish_admission_request_with_sha256"
            />
            <p>发布带内容摘要的 instance 请求。</p>
          </div>
          <b aria-hidden="true">→</b>
          <div>
            <span>SYNCER</span>
            <CodeReference module="fs_diloco.runtime.syncer" symbol="_admit_requests" />
            <p>验证 run、descriptor、stream 和 launch 授权。</p>
          </div>
          <b aria-hidden="true">→</b>
          <div>
            <span>AUTHORITY</span>
            <CodeReference
              module="fs_diloco.storage.authority"
              owner="LeaderSession"
              symbol="admit_incarnation"
              kind="method"
            />
            <p>提交当前 instance fence 和恢复位置。</p>
          </div>
          <b aria-hidden="true">→</b>
          <div>
            <span>LEARNER</span>
            <CodeReference module="fs_diloco.storage.admission" symbol="read_admission_response" />
            <p>读取并在导入 Torch 前再次校验响应。</p>
          </div>
        </div>
        <p>
          准入响应中的
          <CodeReference
            module="fs_diloco.protocol.contributor"
            symbol="ContributorFence"
            kind="class"
          />
          用当前 instance、逻辑 stream 和 stream epoch 表示唯一有效的 Learner incarnation；
          <code>resume</code> 则给出下一个 cycle 序号、数据游标和上一份 receipt ID。bootstrap
          请求最多等待 <code>bootstrap_admission_timeout_seconds</code>；该值不再叠加 leader recovery 时间。
          初始重叠窗口结束后到达的请求由 Syncer 主循环继续处理。
        </p>
      </section>

      <section id="learner-cycle">
        <h2>4. Learner 本地 cycle</h2>
        <p>
          准入成功后，
          <CodeReference module="fs_diloco.runtime.learner" symbol="run_admitted_learner" />
          才加载模型，并等待当前 leader 发布 latest 或 terminal。真实数据 Learner 不加载 tokenizer，也不调用
          <code>load_dataset</code>。模型参数和 latest 校验通过后，Learner 严格读取
          <code>control/data_artifact.json</code>，验证 manifest、只读文件大小和 tensor schema，再保留一个只读映射供本地训练使用。
          payload SHA-256 和 token 范围只在唯一 builder 发布时计算，不在每个 Learner 启动时重复扫描。
        </p>
        <ol className="source-steps">
          <li>
            <span>4.1</span>
            <div><strong>恢复数据位置。</strong><p><code>IndexedBlockCursor</code> 使用 contributor key、数据配方基础身份、seed、stream 编号和 authority 中的 <code>data_cursor</code> 构造确定性分片，并按 index 只复制当前 micro-batch 的 block。</p></div>
          </li>
          <li>
            <span>4.2</span>
            <div><strong>完成一个优化器步骤。</strong><p>每个 inner step 执行清零梯度、若干 micro batch 前向和反向传播、可选梯度裁剪、optimizer step 和 scheduler step。</p></div>
          </li>
          <li>
            <span>4.3</span>
            <div>
              <strong>记录处理量。</strong>
              <p>
                <CodeReference
                  module="fs_diloco.protocol.token_accounting"
                  owner="TrainingSegmentAccumulator"
                  symbol="record_step"
                  kind="method"
                />
                记录连续的 local step、token、样本、loss 和可选 grad norm。
              </p>
            </div>
          </li>
          <li>
            <span>4.4</span>
            <div><strong>按配置检查新全局版本。</strong><p><code>poll_latest_during_inner_steps</code> 启用时，检查间隔由 <code>inner_poll_interval_steps</code> 决定；策略可能直接替换模型，或保留本地增量。</p></div>
          </li>
        </ol>
        <p>
          如果中途采纳新全局版本，
          <CodeReference
            module="fs_diloco.protocol.token_accounting"
            owner="TrainingSegmentAccumulator"
            symbol="replace_base"
            kind="method"
          />
          会区分「数学上仍然保留的有效工作」与「因直接替换而丢弃的本地工作」。因此
          <code>processed_tokens = effective_tokens + local_discarded_tokens</code> 始终成立。
        </p>
      </section>

      <section id="publication">
        <h2>5. 发布 receipt 与 proposal</h2>
        <p>
          cycle 结束时，
          <CodeReference
            module="fs_diloco.protocol.token_accounting"
            owner="TrainingSegmentAccumulator"
            symbol="finalize_cycle"
            kind="method"
          />
          生成本轮记账结果。<code>effective_tokens &gt; 0</code> 时，Learner 发布参数 payload 和
          <CodeReference
            module="fs_diloco.protocol.proposal"
            symbol="FullUpdateProposal"
            kind="class"
          />
          ；有效 token 为 0 时，只发布 receipt，不伪造空 proposal。
        </p>
        <div className="artifact-sequence">
          <article>
            <span>A</span><strong>参数 payload</strong>
            <p><code>publish_safetensors_immutable()</code> 写入 <code>local_params</code>，并返回大小和 SHA-256。</p>
          </article>
          <article>
            <span>B</span><strong>Cycle receipt</strong>
            <p>记录完整 processed/effective/discarded token 关系、数据游标和计划中的 update ID。</p>
          </article>
          <article>
            <span>C</span><strong>Proposal</strong>
            <p>绑定 receipt 摘要、base version、参数文件身份、tensor schema 和 contributor fence。</p>
          </article>
          <article>
            <span>D</span><strong>Repairable pointer</strong>
            <p><code>updates/latest/&lt;stream&gt;.json</code> 指向该 stream 当前 proposal，允许下一轮覆盖缓存。</p>
          </article>
        </div>
        <p>
          Learner 随后调用
          <CodeReference module="fs_diloco.storage.control" symbol="wait_for_receipt_barrier" />
          。在收到 receipt ack、drain 或 terminal 前，Learner 不进入下一 cycle，避免当前 pointer 被过早覆盖。
        </p>
      </section>

      <section id="ingestion">
        <h2>6. Syncer 摄取</h2>
        <p>
          每次主循环先调用
          <CodeReference module="fs_diloco.runtime.syncer" symbol="_ingest_proposals" />
          。它只扫描当前 contributor fence 对应的规范路径，并优先补齐 receipt，再读取每个 stream 的当前 proposal pointer。
        </p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>校验</th><th>失败时的结果</th><th>成功后写入</th></tr></thead>
            <tbody>
              <tr><td>receipt 的 cycle 序号必须连续，<code>data_cursor_start</code> 必须等于 authority 进度。</td><td>拒绝该观察；不推进 contributor progress。</td><td><code>cycle_receipts</code>、<code>contributor_progress</code> 和 token fate。</td></tr>
              <tr><td>proposal 必须引用当前 receipt，并匹配其 update 计划和 payload 身份；fence 与 cycle 事实从 receipt 读取。</td><td>记录 conflict、quarantine 或 stale-fence disposition。</td><td><code>updates</code> 中的 pending proposal。</td></tr>
              <tr><td>同一 stream 只能有一份当前 pending proposal。</td><td>较旧或迟到的 proposal 被标记 dropped。</td><td>最新合法 proposal 保持 pending。</td></tr>
            </tbody>
          </table>
        </div>
        <p>
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderSession"
            symbol="ingest_cycle_receipt"
            kind="method"
          />
          和
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LeaderSession"
            symbol="ingest_proposal"
            kind="method"
          />
          都通过内容派生的 command ID 执行。完全相同的重放返回原结果；相同 ID 对应不同内容时触发冲突。
        </p>
      </section>

      <section id="merge-commit">
        <h2>7. 选择、合并与提交</h2>
        <p>
          pending contributor 达到 <code>quorum_min</code> 后，
          <CodeReference module="fs_diloco.runtime.syncer" symbol="_wait_for_merge_candidates" />
          在 <code>quorum_collection_grace_seconds</code> 内继续收集，最多到 <code>quorum_max</code>。
          当 backlog 足够组成两批完整 quorum 时，<code>_normal_merge_quorum_max()</code> 只取一批
          <code>quorum_min</code>，给下一次提交保留完整候选集。
        </p>
        <p>
          <CodeReference
            module="fs_diloco.runtime.services.merge"
            owner="MergeService"
            symbol="merge_once"
            kind="method"
          />
          调用 authority 的 <code>try_select_batch()</code> 固定选择顺序。随后按有效 token 加权，并对基于旧版本的 proposal 施加陈旧度折扣：
        </p>
        <CodeBlock label="当前合并公式">{mergeMath}</CodeBlock>
        <p>
          <CodeReference module="fs_diloco.protocol.merge" symbol="normalized_update_weights" />
          保证权重为正、有限且归一化；
          <CodeReference module="fs_diloco.protocol.merge" symbol="weighted_average_tensors" />
          按确定顺序逐个读取参数张量，避免同时保留所有 proposal 的完整副本。
        </p>
        <ol className="commit-phases">
          <li><span>SELECTED</span><p>authority 锁定 batch、target version 和 reduction order。</p></li>
          <li><span>PREPARED</span><p><code>prepare_publication()</code> 登记两个目标文件的路径、大小和内容摘要；optimizer metadata 绑定 weight digest。</p></li>
          <li><span>PUBLISHED</span><p>权重和外层优化器状态以不可变文件发布。</p></li>
          <li><span>COMMITTED</span><p><code>commit_merge()</code> 再次验证 leader、controller、selection 和 contributor fence，然后一次事务推进版本、proposal 状态和 token fate。</p></li>
          <li><span>PROJECTED</span><p><code>ControlPublisher.publish_latest()</code> 把已提交版本投影到 epoch-scoped control 和固定路径缓存。</p></li>
        </ol>
      </section>

      <section id="adoption">
        <h2>8. Learner 采纳全局版本</h2>
        <p>
          receipt ack 只表示 Syncer 已摄取本轮证据，不表示该 proposal 已经进入全局版本。Learner 是否等待和如何使用后续 latest，由
          <CodeReference module="fs_diloco.runtime.adoption" symbol="make_global_adoption_strategy" />
          选择的策略决定。
        </p>
        <div className="strategy-grid">
          <article>
            <span><code>replace</code></span>
            <h3>直接替换</h3>
            <p>加载最新全局参数，重建 inner optimizer，并把尚未保留的本地工作记为 local discarded。</p>
            <CodeReference
              module="fs_diloco.runtime.adoption"
              symbol="ReplaceGlobalAdoptionStrategy"
              kind="class"
            />
          </article>
          <article>
            <span><code>rebase_post_publish_delta</code></span>
            <h3>重放本地增量</h3>
            <p>保存刚发布参数作为 anchor；新 latest 出现后，把此后的本地变化加到新全局参数上，并保留 inner optimizer 状态。</p>
            <CodeReference
              module="fs_diloco.runtime.adoption"
              symbol="RebaseGlobalAdoptionStrategy"
              kind="class"
            />
          </article>
          <article>
            <span><code>predict_post_publish_global</code></span>
            <h3>预测后对账</h3>
            <p>使用当前全局参数、外层 momentum 和本地参数估计下一全局状态；真实版本出现后必须在超时内对账。</p>
            <CodeReference
              module="fs_diloco.runtime.adoption"
              symbol="PredictGlobalAdoptionStrategy"
              kind="class"
            />
          </article>
        </div>
      </section>

      <section id="normal-invariants">
        <h2>正常路径不变量</h2>
        <ul className="boundary-list">
          <li>只有已通过 admission 的 Learner 才导入 Torch 并占用模型资源。</li>
          <li>一个逻辑 stream 同时只有一个 current instance fence。</li>
          <li>receipt 序号、哈希链和数据游标必须连续，替换实例不能跳过或重复已摄取数据。</li>
          <li>每个 stream 同时最多贡献一份 pending proposal；旧 proposal 有明确 dropped fate。</li>
          <li>只有 SQLite 中的 committed version 是全局检查点；独立存在的参数文件不是。</li>
          <li>每份 processed token 最终进入 local discarded、direct applied、dropped、unpublished 或终态处置之一。</li>
        </ul>
      </section>
    </DocsPage>
  );
}
