const stages = [
  ["01", "初始化", "固化配置与启动身份"],
  ["02", "准入", "绑定 stream 与 instance"],
  ["03", "本地训练", "推进数据游标并记账"],
  ["04", "发布", "receipt、proposal、payload"],
  ["05", "摄取", "校验身份并写入 authority"],
  ["06", "合并", "选择、加权与外层优化"],
  ["07", "提交", "发布全局版本与控制缓存"],
] as const;

export function TrainingFlowDiagram() {
  return (
    <div className="training-flow-diagram" aria-label="FS-DiLoCo 一次训练循环的七个阶段">
      {stages.map(([number, title, detail], index) => (
        <div className="training-flow-stage" key={number}>
          <span>{number}</span>
          <div>
            <strong>{title}</strong>
            <small>{detail}</small>
          </div>
          {index < stages.length - 1 ? <b aria-hidden="true">→</b> : null}
        </div>
      ))}
    </div>
  );
}

const recoveryStages = [
  ["发现异常", "超时、身份不符、内容校验失败或调度器证据不确定"],
  ["冻结影响", "lease、epoch、contributor fence 或终态快照阻止过期写入"],
  ["读取权威状态", "只从已提交版本、成员进度和持久化请求恢复"],
  ["重放或替换", "使用相同 command ID 重试，或签发新的受限 instance"],
  ["验证恢复", "检查 receipt 链、数据游标、版本与 token 去向"],
] as const;

export function RecoveryFlowDiagram() {
  return (
    <div className="recovery-flow-diagram" aria-label="FS-DiLoCo 容错处理顺序">
      {recoveryStages.map(([title, detail], index) => (
        <div key={title}>
          <span>{String(index + 1).padStart(2, "0")}</span>
          <section>
            <strong>{title}</strong>
            <p>{detail}</p>
          </section>
        </div>
      ))}
    </div>
  );
}
