import type { Metadata } from "next";
import { CodeReference } from "../../../components/CodeReference";
import { Callout } from "../../../components/Content";
import { DocsPage } from "../../../components/DocsPage";

export const metadata: Metadata = {
  title: "正常训练：源码执行路径",
  description: "按当前四表 authority 解释初始化、注册、训练、contribution 和 merge。",
};

const toc = [
  { id: "bootstrap", label: "1. 初始化 current run" },
  { id: "registration", label: "2. Learner 注册" },
  { id: "cycle", label: "3. 完整 inner cycle" },
  { id: "contribution", label: "4. 声明与发布" },
  { id: "merge", label: "5. staged grace 与 merge" },
  { id: "adoption", label: "6. 全局版本采纳" },
  { id: "invariants", label: "当前设计不变量" },
];

export default function NormalTrainingPage() {
  return (
    <DocsPage
      eyebrow="NORMAL PATH"
      title="正常训练：源码执行路径"
      lede="当前运行只依赖 config.yaml、control/run.json、四张 SQLite 表，以及表中引用的 Safetensors 文件。本页按真实调用顺序展开正常路径。"
      toc={toc}
      previous={{ href: "/training-flow", label: "训练流程总览" }}
      next={{ href: "/training-flow/fault-tolerance", label: "故障与容错" }}
    >
      <section id="bootstrap">
        <h2>1. 初始化 current run</h2>
        <p>
          <CodeReference module="fs_diloco.tools.init_run" symbol="initialize_run" />
          在 compute node 构造模型、内存参数结构和外层优化器初始状态。它在同父目录 staging root 中写入
          <code>config.yaml</code>、<code>control/run.json</code>、
          <code>control/authority.sqlite3</code>、全部 vacant slot、版本 0 weights 和 outer sidecar，
          完成结构检查与 fsync 后一次 rename 到 final root。
        </p>
        <p>
          <CodeReference module="fs_diloco.storage.run_initializer" symbol="load_runtime_run" />
          是 Actor 使用的唯一 current-root loader。它验证真实目录、只读 config/run record、规范 shared root 和
          authority 路径；不会读取旧布局，也不会要求四张表仍处于初始值。
        </p>
        <Callout title="初始化边界" tone="note">
          <p>版本 0 已由 initializer 完整发布。Syncer 不再创建 genesis，也没有动态控制文件需要修复。</p>
        </Callout>
      </section>

      <section id="registration">
        <h2>2. Learner 注册</h2>
        <p>
          Launcher 先为目标 slot 持久化 pending launch，再把同一个 request ID 传给独立 Learner。
          <CodeReference module="fs_diloco.runtime.learner_entrypoint" symbol="register_learner" />
          使用 fresh UUID、stream、placement、规范 PBS job ID 和 request ID 调用
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="_LearnerRegistrationRole"
            symbol="register"
            kind="method"
          >
            LearnerAuthority.register
          </CodeReference>
          。单一 transaction 消费 started request、安装 current owner 并清空 pending 字段。
        </p>
        <p>注册完成后才延迟导入 Torch，并进入 <code>run_registered_learner</code>。没有文件 inbox、响应轮询或旁路成员对象。</p>
      </section>

      <section id="cycle">
        <h2>3. 完整 inner cycle</h2>
        <p>
          <CodeReference module="fs_diloco.runtime.learner" symbol="run_registered_learner" />
          从 authority 读取当前 global 和自己的 slot，加载表中引用的 weights，恢复 cursor 与 optimizer-step 进度，
          然后执行配置规定的完整 inner cycle。训练中只在固定边界观察 global、phase、owner 和自己的 contribution。
        </p>
        <p>
          真实数据直接打开 resolved 的外部 Safetensors 输入；参数结构只在内存构建。run root 不保存数据绑定、
          参数索引副本或动态 latest 文件。
        </p>
      </section>

      <section id="contribution">
        <h2>4. 声明与发布</h2>
        <p>
          完整 cycle 后，Learner 先调用
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LearnerAuthority"
            symbol="declare_inner_cycle"
            kind="method"
          />
          ，把 <code>(base_global_version, learner_id)</code> 行、声明时间、cursor 和累计 optimizer steps
          原子提交。声明成功前不会创建 payload。
        </p>
        <p>
          随后 Learner 用 UUID attempt 路径 create-only 发布 update Safetensors，再调用
          <CodeReference
            module="fs_diloco.storage.authority"
            owner="LearnerAuthority"
            symbol="publish_local_update"
            kind="method"
          />
          ，把相对路径、snapshot steps、snapshot tokens、cycle mean loss 和进度写回同一行。
          文件先于 SQL；旧 identity 被 fence 且进程确认终止后，replacement 路径在线清理其无引用 attempt，
          其余 residue 由终态离线清理处理。Learner 读取新 global G 后，还会删除自己在 base ≤ G−2
          发布的 update，只保留 base G−1；读取终态 K 后删除自己的全部 update。这些删除不修改 contribution 行。
        </p>
      </section>

      <section id="merge">
        <h2>5. staged grace 与 merge</h2>
        <p>
          Syncer 只查询 current base 的 contribution。达到 <code>quorum_min</code> 后，
          <CodeReference module="fs_diloco.runtime.syncer" symbol="collect_staged_grace" />
          按 <code>0.7T → 1.0T → n×0.2T</code> 观察新声明，并在达到 <code>quorum_max</code> 或一个扩展窗口没有新声明时冻结一次候选集。
        </p>
        <p>
          <CodeReference
            module="fs_diloco.runtime.services.merge"
            owner="MergeService"
            symbol="merge_once"
            kind="method"
          />
          按 Learner ID 排序，用 <code>tokens² / steps</code> 归一化权重流式归约 payload，计算
          <code>theta_G - P_bar</code> 并执行外层优化器。新 weights 与 outer sidecar 先 create-only 发布，
          随后由 leader-fenced transaction 把 <code>global_model</code> 精确推进到 G+1。CAS 成功后，Syncer
          删除版本 ≤ G−1 的旧 global artifact，只保留新 G+1 与前一版本；该文件清理不修改 SQLite。
        </p>
      </section>

      <section id="adoption">
        <h2>6. 全局版本采纳</h2>
        <p>
          Learner 的 replace、rebase 和 predict 策略只决定进程内张量如何采纳 fresh G。
          Authority 中只保留稳定 slot 进度和当前 base contribution；没有跨版本历史、摘要参数或第二套控制状态。
        </p>
      </section>

      <section id="invariants">
        <h2>当前设计不变量</h2>
        <ul>
          <li>每个 Learner 对一个 base 最多有一行 contribution；声明必须先于 payload 发布。</li>
          <li>Syncer 只合并精确 current base，候选冻结后不再扩张。</li>
          <li>每次正常 merge 只提交 G+1；达到配置 K 后不再接受训练或 contribution 写入。</li>
          <li>所有正式状态来自四张表；日志、metrics 和 diagnostics 永远不是 authority。</li>
        </ul>
      </section>
    </DocsPage>
  );
}
