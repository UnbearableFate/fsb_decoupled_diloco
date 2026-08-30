import type { Metadata } from "next";
import { Callout } from "../../components/Content";
import { DocsPage } from "../../components/DocsPage";

export const metadata: Metadata = {
  title: "Concepts",
  description: "理解 current-base contribution、slot ownership、leader fence 与四表 authority。",
};

const toc = [
  { id: "decoupled", label: "Decoupled DiLoCo" },
  { id: "authority", label: "四表 authority" },
  { id: "ownership", label: "Slot ownership" },
  { id: "contribution", label: "Contribution 与 merge" },
  { id: "fencing", label: "Fencing" },
  { id: "terminal", label: "Terminal metrics" },
];

export default function ConceptsPage() {
  return (
    <DocsPage
      eyebrow="MENTAL MODEL"
      title="Concepts"
      lede="当前设计刻意减少协议对象：独立 Actor 通过固定 slot、current-base contribution 和 leader-fenced transaction 协作。"
      toc={toc}
      previous={{ href: "/getting-started", label: "Getting Started" }}
      next={{ href: "/user-guide", label: "User Guide" }}
    >
      <section id="decoupled">
        <h2>Decoupled DiLoCo</h2>
        <p>
          Learner 独立执行本地优化并发布完整参数向量；Syncer 不参与反向传播，而是在达到 quorum 后对多个向量加权平均，
          再执行外层优化器并提交下一个全局版本。Actor 不要求同一 collective allocation，也不使用 rank barrier。
        </p>
      </section>

      <section id="authority">
        <h2>四表 authority</h2>
        <p>
          <code>global_model</code>、<code>run_state</code>、<code>learner_slots</code> 和
          <code>learner_contributions</code> 是完整 source of truth。run root 只再包含 immutable config/run record、
          被表引用的大张量与非权威 diagnostics。
        </p>
        <Callout title="没有动态 JSON 状态" tone="note">
          <p>Actor 不从目录扫描、latest pointer、历史表或控制文件恢复正式进度。</p>
        </Callout>
      </section>

      <section id="ownership">
        <h2>Slot ownership</h2>
        <p>
          Stream pool 是固定 logical shard 集合。每个 slot 同时最多有一个 current Learner owner 和一个 pending launch。
          注册 transaction 消费与 slot 匹配的 started request，并安装 fresh Learner UUID、placement 和 PBS job ID。
          Replacement 必须先 fence 旧 owner，才可创建新 request。
        </p>
      </section>

      <section id="contribution">
        <h2>Contribution 与 merge</h2>
        <p>
          Learner 完成整个 inner cycle 后，先为 <code>(base G, learner_id)</code> 插入声明行，再发布 UUID-namespaced
          Safetensors 并补齐 snapshot steps、tokens、loss 和路径。Syncer 只读取精确 current G 的完整 publication。
        </p>
        <p>
          候选权重为 <code>T_i² / S_i</code>，其中 T 是从 base 起累计 token，S 是累计 optimizer steps。
          权重归一化后按 Learner ID 顺序流式归约；没有 staleness 项，也不跨 base 回退。
        </p>
      </section>

      <section id="fencing">
        <h2>Fencing</h2>
        <p>
          Leader fence 由 owner UUID、单调 epoch 和 lease expiry 组成。所有 Syncer business write 在 transaction 内检查同一 fence。
          Learner write 则检查 stream 的 current owner、phase、base version 与单调 progress。旧进程即使仍能访问文件系统，也无法推进 authority。
        </p>
      </section>

      <section id="terminal">
        <h2>Terminal metrics</h2>
        <p>
          G 达到配置 K 后，系统先解决 pending launch，再冻结注册并解决每个 slot。全部结束后，finalize transaction
          将 created/finalized time、training time、final mean loss 和 report count 写入 <code>run_state</code>。
          正式分析只复制这组字段，不从历史 contribution 或日志重算。
        </p>
      </section>
    </DocsPage>
  );
}
