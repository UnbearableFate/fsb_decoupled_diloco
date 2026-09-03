import type { Metadata } from "next";
import { ApiEntry } from "../../components/ApiEntry";
import { CodeReference } from "../../components/CodeReference";
import { Callout, CodeBlock } from "../../components/Content";
import { DocsPage } from "../../components/DocsPage";
import {
  apiModuleIndex,
  apiReferenceStats,
} from "../../reference-data/api-index";
import { sourceUrl } from "../../site";

export const metadata: Metadata = {
  title: "Reference",
  description: "FS-DiLoCo 的 CLI、配置、Python API 和运行目录参考。",
};

const toc = [
  { id: "python-modules", label: "完整 Python API" },
  { id: "cli", label: "CLI Reference" },
  { id: "config", label: "Configuration Reference" },
  { id: "python-api", label: "常用 Python API" },
  { id: "filesystem", label: "Filesystem Reference" },
  { id: "status", label: "状态与错误语义" },
];

const apiPackageGroups = apiModuleIndex
  .filter((item) => item.isPackage)
  .map((packageItem) => ({
    packageItem,
    modules: apiModuleIndex.filter(
      (item) => !item.isPackage && item.package === packageItem.module,
    ),
  }));

const tree = `/path/to/run/
├── config.yaml
├── control/
│   ├── run.json
│   └── authority.sqlite3
├── globals/
│   ├── genesis/g0/<attempt>.safetensors
│   └── e<epoch>/<syncer>/g<version>/<attempt>.safetensors[.outer]
├── updates/g<base>/<learner>--<uuid>.safetensors
└── diagnostics/                     # 只创建已启用的目录
    ├── learner/<learner>.jsonl
    ├── syncer/<owner>.jsonl
    └── validation/g<version>.json`;

export default function ReferencePage() {
  return (
    <DocsPage
      eyebrow="LOOKUP"
      title="Reference"
      lede="本章覆盖 fs_diloco 的全部当前 Python 模块，并保留 CLI、配置和运行目录契约。每个模块页面按类、类成员、函数、参数、返回值、异常和源码位置组织。"
      toc={toc}
      previous={{ href: "/architecture", label: "Architecture" }}
      next={{ href: "/experiments", label: "Experiments" }}
    >
      <section id="python-modules">
        <h2>完整 Python API</h2>
        <p>
          下列目录由当前 <code>fs_diloco/**/*.py</code> 源码生成。每个 Python 文件对应一个独立页面；
          包的 <code>__init__.py</code> 使用包路径作为页面地址。
        </p>
        <div className="api-coverage-strip">
          <div><strong>{apiReferenceStats.modules}</strong><span>模块页面</span></div>
          <div><strong>{apiReferenceStats.classes}</strong><span>类</span></div>
          <div><strong>{apiReferenceStats.functions}</strong><span>模块函数</span></div>
          <div><strong>{apiReferenceStats.methods}</strong><span>方法与属性</span></div>
          <div><strong>{apiReferenceStats.symbols}</strong><span>已记录元素</span></div>
        </div>
        <Callout title="覆盖边界" tone="note">
          <p>
            Reference 记录模块体直接声明的类、模块变量和函数，以及类字段、实例字段、方法与属性。
            <code>Raises</code> 列表只统计当前函数体直接执行的 <code>raise</code>；被调用函数仍可能抛出其他异常。
          </p>
        </Callout>
        <div className="api-package-catalog">
          {apiPackageGroups.map(({ packageItem, modules }) => (
            <section key={packageItem.module}>
              <header>
                <div>
                  <span>PACKAGE</span>
                  <h3><a href={packageItem.route}><code>{packageItem.module}</code></a></h3>
                </div>
                <strong>{modules.length} modules</strong>
              </header>
              <p>{packageItem.summary}</p>
              {modules.length > 0 ? (
                <div>
                  {modules.map((moduleItem) => (
                    <a href={moduleItem.route} key={moduleItem.module}>
                      <code>{moduleItem.module.split(".").at(-1)}</code>
                      <span>{moduleItem.summary}</span>
                    </a>
                  ))}
                </div>
              ) : (
                <small>该包当前只包含 <code>__init__.py</code>。</small>
              )}
            </section>
          ))}
        </div>
      </section>

      <section id="cli">
        <h2>CLI Reference</h2>
        <p>
          所有路径参数均应使用目标节点可解析的路径。运行期入口必须指向初始化时固化的
          <code>config.yaml</code>，不能替换为原始配置。
        </p>
        <div className="cli-list">
          <article>
            <header><code>python -m fs_diloco.tools.launch_independent_run</code><span>PRIMARY</span></header>
            <p>初始化一个 Full Protocol run，并可选地提交独立 Syncer 与 Learner PBS job。</p>
            <dl>
              <div><dt><code>--config PATH</code></dt><dd>必填。当前 YAML 配置。</dd></div>
              <div><dt><code>--run-id ID</code></dt><dd>可选。安全身份组件；省略时自动生成。</dd></div>
              <div><dt><code>--shared-root PATH</code></dt><dd>可选。运行根目录；省略时位于项目 <code>runs/</code> 下。</dd></div>
              <div><dt><code>--project-root PATH</code></dt><dd>默认当前目录。用于缺省运行目录和 PBS 脚本路径。</dd></div>
              <div><dt><code>--submit</code></dt><dd>实际调用 <code>qsub</code>。省略时仍会初始化 run。</dd></div>
              <div><dt><code>--actor-queue QUEUE</code></dt><dd>提交时必填。所有独立 actor 的 PBS 队列。</dd></div>
              <div><dt><code>--syncer-walltime HH:MM:SS</code></dt><dd>提交时必填，至少 10 分钟。</dd></div>
              <div><dt><code>--learner-walltime HH:MM:SS</code></dt><dd>提交时必填，至少 10 分钟。</dd></div>
              <div><dt><code>--log-root PATH</code></dt><dd>提交时必填。新的绝对 actor 日志目录。</dd></div>
            </dl>
          </article>

          <article>
            <header><code>python -m fs_diloco.tools.init_run</code><span>BOOTSTRAP</span></header>
            <p>只初始化运行根目录，不提交独立 Actor。</p>
            <dl>
              <div><dt><code>--config PATH</code></dt><dd>必填。当前 YAML 配置。</dd></div>
              <div><dt><code>--run-id ID</code></dt><dd>覆盖配置中的 run ID。</dd></div>
              <div><dt><code>--shared-root PATH</code></dt><dd>覆盖配置中的 shared root。</dd></div>
            </dl>
          </article>

          <article>
            <header><code>python -m fs_diloco.syncer</code><span>RUNTIME</span></header>
            <p>启动一个 fenced Syncer candidate。候选必须先加载 current run，再申请 leader lease。</p>
            <dl>
              <div><dt><code>--config PATH</code></dt><dd>必填，且必须等于 immutable resolved config。</dd></div>
              <div><dt><code>--shared-root PATH</code></dt><dd>必填。已完成 bootstrap 的运行根目录。</dd></div>
            </dl>
          </article>

          <article>
            <header><code>python -m fs_diloco.learner</code><span>RUNTIME</span></header>
            <p>启动 torch-free 注册入口；slot 注册成功后进入训练 runtime。</p>
            <dl>
              <div><dt><code>--config PATH</code></dt><dd>必填，且必须等于 immutable resolved config。</dd></div>
              <div><dt><code>--shared-root PATH</code></dt><dd>必填。已完成 bootstrap 的运行根目录。</dd></div>
              <div><dt><code>--bootstrap-slot N</code></dt><dd>初始实例使用，与 launch request 互斥。</dd></div>
              <div><dt><code>--launch-request-id ID</code></dt><dd>授权 replacement 或 scale-out 时使用。</dd></div>
              <div><dt><code>--stream-id N</code></dt><dd>Launch request 授权的目标 stream。</dd></div>
              <div><dt><code>--replace-instance-id ID</code></dt><dd>可选。被替换的 current instance。</dd></div>
            </dl>
          </article>

          <article>
            <header><code>python -m fs_diloco.tools.analysis SHARED_ROOT</code><span>READ ONLY</span></header>
            <p>汇总四表 authority，校验当前保留的全局模型文件，并可对 Learner 数、全局步和 finalized phase 执行断言。贡献记录中的 update 路径是历史元数据，对应文件可能已按保留策略清理。</p>
            <dl>
              <div><dt><code>--expected-learners N</code></dt><dd>要求当前或 terminal fence 数量等于 N。</dd></div>
              <div><dt><code>--expected-global-steps N</code></dt><dd>要求 latest committed version 等于 N。</dd></div>
              <div><dt><code>--require-terminal</code></dt><dd>要求 <code>run_state.phase=finalized</code>。</dd></div>
            </dl>
          </article>

          <article>
            <header><code>python -m fs_diloco.tools.request_terminal_close</code><span>MUTATING</span></header>
            <p>达到目标版本后，获取正常 leader fence 并提交同一 preclosing transaction。</p>
          </article>
          <article>
            <header><code>python tools/clean_run.py</code><span>REPOSITORY MAINTENANCE</span></header>
            <p>该命令不是 runtime API。默认向标准输出写清理 inventory；执行时要求显式指定 run root 外部的新 manifest 路径。</p>
          </article>
        </div>
      </section>

      <section id="config">
        <h2>Configuration Reference</h2>
        <p>
          下表的默认值来自 <code>fs_diloco.core.config.Config</code> dataclass，
          不等同于仓库示例配置的具体值。所有浮点值必须有限。
        </p>
        <div className="table-wrap config-table">
          <table>
            <thead>
              <tr><th>段</th><th>当前字段与默认值</th><th>关键约束</th></tr>
            </thead>
            <tbody>
              <tr>
                <td><code>run</code></td>
                <td><code>name=full_protocol</code>、<code>run_id=null</code>、<code>shared_root=null</code>。</td>
                <td>ID 只能使用安全字符；shared root 不能为空。</td>
              </tr>
              <tr>
                <td><code>model</code></td>
                <td><code>name_or_path=synthetic-tiny</code>、revision、tokenizer revision、dtype、compile、synthetic shape。</td>
                <td>dtype 只有 <code>float32</code> 或 <code>bfloat16</code>；revision 可省略，也可使用 provider 支持的普通值；允许本地路径。</td>
              </tr>
              <tr>
                <td><code>data</code></td>
                <td><code>dataset_name=synthetic</code>、config/revision、<code>train_split=train</code>、<code>block_size=16</code>、<code>cache_dir=null</code>。</td>
                <td>revision 可选，允许本地路径；本地输入的 cache 只在单个 run 内复用。block size 至少 2；resolve 后 cache root 是绝对、无符号链接的共享路径。</td>
              </tr>
              <tr>
                <td><code>sync</code></td>
                <td><code>quorum_min=4</code>、<code>quorum_max=8</code>、<code>quorum_collection_grace_seconds=2.0</code>、<code>scan_interval_seconds=2.0</code>、<code>stop_after_outer_steps=25</code>。</td>
                <td><code>1 ≤ min ≤ max ≤ membership.stream_pool_size</code>；达到 min 后按 staged grace 收集 current-base contribution；K 是唯一停止目标。</td>
              </tr>
              <tr>
                <td><code>syncer</code></td>
                <td><code>debug_enabled=false</code>、<code>device=auto</code>、<code>compute_dtype=float32</code>、<code>publish_dtype=float32</code>。</td>
                <td>debug 开关只控制 Syncer JSONL；device 只有 <code>auto</code>、<code>cpu</code>、<code>cuda</code>；dtype 必须受支持。</td>
              </tr>
              <tr>
                <td><code>wandb</code></td>
                <td><code>enabled=false</code>、<code>mode=offline</code>、可选 entity 和 tags。</td>
                <td>仅由 Syncer 延迟初始化；任何 W&B 故障都不改变本地协议状态。</td>
              </tr>
              <tr>
                <td><code>validation</code></td>
                <td>独立开关、全局版本间隔、数据集身份、split、制品路径、batch size 和 batch 上限。</td>
                <td>验证结果按 due version 单独发布；验证开关不依赖任一 debug 开关。</td>
              </tr>
              <tr>
                <td><code>membership</code></td>
                <td><code>stream_pool_size=8</code>、<code>bootstrap_instances=8</code>、<code>heartbeat_dead_after_seconds=300.0</code>。</td>
                <td>Bootstrap 数量不得超过 stream pool；heartbeat liveness 边界必须为正。</td>
              </tr>
              <tr>
                <td><code>scaling</code></td>
                <td>开关、目标容量、低容量阈值与连续窗口、cooldown、launch budget/TTL、reconcile interval 和 PBS script/queue/walltime。</td>
                <td>启用时 walltime 必填且至少 10 分钟；TTL 至少覆盖两次 reconcile。</td>
              </tr>
              <tr>
                <td><code>terminal</code></td>
                <td><code>drain_ack_timeout_seconds=300.0</code>、<code>registration_visibility_grace_seconds=10.0</code>。</td>
                <td>只在 G=K 后使用；关闭期不执行 terminal merge。</td>
              </tr>
              <tr>
                <td><code>training</code></td>
                <td><code>inner_steps=100</code>、<code>micro_batch_size=2</code>、<code>gradient_accumulation_steps=8</code>、<code>seed=1337</code> 和可选 grad clip。</td>
                <td>inner step、micro batch 和 gradient accumulation 必须为正；grad clip 提供时必须大于 0。</td>
              </tr>
              <tr>
                <td><code>inner_optimizer</code></td>
                <td><code>name=adamw</code>、lr、betas、eps、weight decay、<code>scheduler=none</code>、warmup、total steps、min ratio。</td>
                <td>只有 AdamW；scheduler 只有 <code>none</code> 或 <code>cosine</code>。</td>
              </tr>
              <tr>
                <td><code>outer_optimizer</code></td>
                <td><code>name=nesterov</code>、<code>lr=0.7</code>、<code>momentum=0.9</code>、weight decay、betas、eps。</td>
                <td>名称只有 <code>sgd</code>、<code>momentum</code>、<code>nesterov</code>、<code>adamw</code>。</td>
              </tr>
              <tr>
                <td><code>io</code></td>
                <td><code>tensor_dtype=float32</code>。</td>
                <td>只有 <code>float32</code> 或 <code>bfloat16</code>。</td>
              </tr>
              <tr>
                <td><code>learner</code></td>
                <td><code>debug_enabled=false</code>、<code>inner_cycle_poll_interval_steps=100</code>、<code>local_continue_poll_interval=3</code>、三种 global adoption strategy、发布后单次等待和 final wait 间隔。</td>
                <td>debug 开关只控制 Learner JSONL；策略与轮询/等待组合由 adoption validator 校验；没有旧 polling feature flag。</td>
              </tr>
              <tr>
                <td><code>leader</code></td>
                <td>lease、renew、clock skew、SQLite busy timeout、candidate wait、learner recovery wait。</td>
                <td>lease 至少是 renew interval 的 5 倍；各层等待时间必须覆盖下层边界。</td>
              </tr>
            </tbody>
          </table>
        </div>
        <Callout title="Source of truth" tone="note">
          <p>
            字段类型、默认值和跨字段约束以
            <CodeReference module="fs_diloco.core.config" symbol="Config" kind="class" /> 与
            <CodeReference module="fs_diloco.core.config" symbol="_normalize_and_validate" />
            为准。YAML 示例用于具体运行，不定义兼容接口。
          </p>
        </Callout>
      </section>

      <section id="python-api">
        <h2>常用 Python API</h2>
        <p>
          以下条目保留面向常见任务的精选说明。完整类和函数列表位于上方模块目录；
          这里的「当前」表示与本站对应的源码 revision，不承诺跨 revision 向后兼容。
        </p>

        <ApiEntry
          id="api-load-config"
          signature="load_config(path: str | Path) -> Config"
          summary="读取一个 YAML mapping，拒绝未知字段，并执行完整结构与语义校验。"
          parameters={[
            { name: "path", type: "str | pathlib.Path", description: "待读取的当前 Full Protocol YAML 文件。" },
          ]}
          returns={<>经过规范化和验证的 <code>Config</code>。</>}
          raises={[
            { name: "ValueError", description: "文件不是 mapping、字段未知、类型错误或跨字段约束失败。" },
          ]}
          note={<>该函数不解析 run ID 和 shared root；运行初始化通常使用 <code>resolve_config()</code>。</>}
          source={sourceUrl("fs_diloco/core/config.py", 360)}
        />

        <ApiEntry
          id="api-resolve-config"
          signature="resolve_config(path, *, run_id=None, shared_root=None, project_root=None) -> Config"
          summary="解析运行期配置：应用显式覆盖，生成缺省 run ID、shared root 和全局 cache root，并执行完整校验。"
          parameters={[
            { name: "path", type: "str | pathlib.Path", description: "输入 YAML 路径。" },
            { name: "run_id", type: "str | None", description: "可选运行 ID 覆盖。" },
            { name: "shared_root", type: "str | None", description: "可选运行根目录覆盖，支持 {run_id} 占位符。" },
            { name: "project_root", type: "str | pathlib.Path | None", description: "缺省 shared root 和 data cache root 的项目基准目录；正式 launcher 必须显式提供。" },
          ]}
          returns={<>字段完整、路径已解析的 <code>Config</code>。</>}
          raises={[
            { name: "ValueError", description: "配置字段或跨字段约束无效。" },
          ]}
          source={sourceUrl("fs_diloco/core/config.py", 382)}
        />

        <ApiEntry
          id="api-initialize-run"
          signature="initialize_run(resolved, *, command_line_arguments=(), fault_hook=None, wall_time=time.time) -> dict[str, Any]"
          summary="在 staging 中创建四表运行根、slot、genesis weights 与 outer state，再通过原子 rename 发布。"
          parameters={[
            { name: "resolved", type: "ResolvedConfig", description: "已经解析且具有 run ID、shared root 和推断参数的配置。" },
            { name: "command_line_arguments", type: "Sequence[str]", description: "原样记录到 control/run.json 的初始化参数。" },
            { name: "fault_hook", type: "Callable[[str], None] | None", description: "仅用于受控 fault-injection 测试的回调。" },
          ]}
          returns="包含 run ID、根目录、authority 相对路径、创建时间、genesis 路径和 recovered 标记的字典。"
          raises={[
            { name: "ValueError", description: "配置缺少 resolved run ID 或 shared root。" },
            { name: "FileExistsError", description: "目标路径已存在且不属于同一完成运行。" },
            { name: "RuntimeError", description: "config、run record、SQLite 或 genesis 身份不一致。" },
          ]}
          note="如果相同 identity 的完整 run 已存在，函数验证并返回该 run；不会覆盖对象。"
          source={sourceUrl("fs_diloco/tools/init_run.py", 46)}
        />

        <ApiEntry
          id="api-load-runtime-run"
          signature="load_runtime_run(final_root: str | Path) -> RuntimeRun"
          summary="加载 current config、run record 与 authority 路径，不要求四张表仍处于初始状态。"
          parameters={[
            { name: "final_root", type: "str | pathlib.Path", description: "已经发布的 current 运行根目录。" },
          ]}
          returns={<>包含 <code>config</code>、<code>run_record</code> 与 <code>RunPaths</code> 的冻结对象。</>}
          raises={[
            { name: "RuntimeError", description: "根目录、只读文件、路径或 authority identity 不符合 current contract。" },
          ]}
          source={sourceUrl("fs_diloco/storage/run_initializer.py", 55)}
        />

        <ApiEntry
          id="api-weights"
          signature="normalized_update_weights(candidates: Iterable[tuple[str, int, int]]) -> dict[str, float]"
          summary="按 current-base snapshot 的 tokens²/steps 计算正权重，并归一化到总和 1。"
          parameters={[
            { name: "candidates", type: "Iterable[tuple[str, int, int]]", description: "每项包含唯一 Learner ID、正整数 snapshot steps 和正整数 snapshot tokens。" },
          ]}
          returns="从 Learner ID 到归一化 float 权重的字典。"
          raises={[
            { name: "ValueError", description: "输入为空、身份重复、steps/tokens 非法，或权重非有限正数。" },
          ]}
          source={sourceUrl("fs_diloco/protocol/merge.py", 10)}
        />

        <ApiEntry
          id="api-outer-step"
          signature="outer_optimizer_step(theta, grad, state, config) -> tuple[Tensor, dict[str, Tensor]]"
          summary="对扁平全局参数执行一次显式外层优化器更新。输入会 detach/clone，不原地修改调用方 tensor。"
          parameters={[
            { name: "theta", type: "torch.Tensor", description: "当前扁平全局参数。" },
            { name: "grad", type: "torch.Tensor", description: "与 theta 同形的外层 pseudo-gradient。" },
            { name: "state", type: "dict[str, torch.Tensor]", description: "step 以及 momentum 或 Adam moments。" },
            { name: "config", type: "OuterOptimizerSection", description: "当前外层优化器参数。" },
          ]}
          returns="新的 theta 与新的 optimizer state。"
          raises={[
            { name: "ValueError", description: "outer optimizer 名称不受支持。" },
          ]}
          note={<>支持 <code>sgd</code>、<code>momentum</code>、<code>nesterov</code> 和 <code>adamw</code>。</>}
          source={sourceUrl("fs_diloco/modeling/outer_optim.py", 23)}
        />

        <ApiEntry
          id="api-runpaths"
          signature="RunPaths(shared_root: pathlib.Path)"
          summary="集中定义 current run 的 config、authority、global、update 和 diagnostic 路径。"
          parameters={[
            { name: "shared_root", type: "pathlib.Path", description: "规范运行根目录。" },
          ]}
          returns="冻结的路径 helper；属性和方法返回 pathlib.Path。"
          note="RunPaths 只构造路径，不证明对象存在或可信。读取前仍需对应的 run identity 与 authority 校验。"
          source={sourceUrl("fs_diloco/storage/paths.py", 13)}
        />
      </section>

      <section id="filesystem">
        <h2>Filesystem Reference</h2>
        <p>
          目录由 <code>RunPaths</code> 定义。以下结构展示主要稳定表面；
          某些控制文件只有在对应生命周期阶段才出现。
        </p>
        <CodeBlock label="Run root">{tree}</CodeBlock>
        <div className="table-wrap">
          <table>
            <thead><tr><th>路径</th><th>契约</th><th>写入者</th></tr></thead>
            <tbody>
              <tr><td><code>config.yaml</code></td><td>唯一 resolved runtime 配置。</td><td>Initializer；只读。</td></tr>
              <tr><td><code>control/run.json</code></td><td>run ID、authority 路径、启动参数和推断参数。</td><td>Initializer；只读。</td></tr>
              <tr><td><code>control/authority.sqlite3</code></td><td><code>global_model</code>、<code>run_state</code>、<code>learner_slots</code>、<code>learner_contributions</code> 四张权威表。</td><td>按角色收窄的 authority command。</td></tr>
              <tr><td><code>updates/g&lt;base&gt;/&lt;learner&gt;--&lt;uuid&gt;.safetensors</code></td><td>先用唯一 UUID attempt 名 create-only 发布，再把相对路径提交到 contribution 行；读取 G 后保留 base G−1，终态不保留 update 文件。</td><td>对应 registered Learner。</td></tr>
              <tr><td><code>globals/genesis/g0/</code></td><td>版本 0 weights 与 outer sidecar。</td><td>Initializer。</td></tr>
              <tr><td><code>globals/e&lt;epoch&gt;/&lt;syncer&gt;/g&lt;version&gt;/</code></td><td>leader-fenced merge 产生的 weights 与 outer sidecar；运行中保留最近两个版本，finalized 后只保留最终版本。</td><td>当前 Syncer。</td></tr>
              <tr><td><code>diagnostics/learner/</code></td><td>Learner debug 启用时，每个身份一份规范 JSONL 和单写者 claim。</td><td>对应 Learner。</td></tr>
              <tr><td><code>diagnostics/syncer/</code></td><td>Syncer debug 启用时，每个 owner 一份规范 JSONL 和单写者 claim。</td><td>当前 Syncer。</td></tr>
              <tr><td><code>diagnostics/validation/g&lt;version&gt;.json</code></td><td>validation 启用且版本满足 cadence 时发布的不可变成功或失败记录。</td><td>当前 Syncer 的 ValidationRunner。</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <section id="status">
        <h2>状态与错误语义</h2>
        <div className="status-grid">
          <article><code>PASS</code><p>Checker 的全部必需断言成立，并且证据 identity 完整。</p></article>
          <article><code>FAIL</code><p>已执行检查并发现一个或多个确定失败。</p></article>
          <article><code>BLOCKED</code><p>缺少运行条件或证据，无法完成所需 gate；不表示通过。</p></article>
          <article><code>REVIEW</code><p>结构化产物需要人工处置，不能作为成功证据。</p></article>
          <article><code>partial</code><p>Launcher 只提交了部分独立 Actor；先读取返回的 submission 结果，再人工处置。</p></article>
          <article><code>REFUSED</code><p>清理工具无法证明目标安全，不执行删除。</p></article>
        </div>
        <Callout title="保留原始机器值" tone="warning">
          <p>
            JSON 状态、enum、字段名和错误原文保持英文机器值。中文说明解释实际语义，
            不改写可供脚本读取的字面量。
          </p>
        </Callout>
      </section>
    </DocsPage>
  );
}
