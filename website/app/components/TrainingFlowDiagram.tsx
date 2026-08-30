const stages = [
  ["01", "初始化", "发布四表 run 与 genesis"],
  ["02", "注册", "消费 pending launch 并绑定 slot"],
  ["03", "本地训练", "推进数据游标并记账"],
  ["04", "声明", "提交 current-base contribution"],
  ["05", "发布", "create-only update 后补齐表行"],
  ["06", "合并", "staged grace、加权与外层优化"],
  ["07", "提交", "leader-fenced G→G+1"],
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
  ["冻结影响", "leader fence、slot owner 和 phase 阻止过期写入"],
  ["读取权威状态", "只从四表已提交版本、slot 进度和 pending request 恢复"],
  ["重放或替换", "使用相同 command ID 重试，或签发新的受限 instance"],
  ["验证恢复", "检查 current owner、cursor、optimizer steps 与全局版本"],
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
