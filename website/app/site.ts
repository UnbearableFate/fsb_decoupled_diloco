export const repositoryUrl =
  "https://github.com/UnbearableFate/fsb_decoupled_diloco";

export const sourceRevision = "288de8d3e4f5fb9e4551f230e033972a0d059e39";

export type SectionItem = {
  href: string;
  label: string;
  description: string;
  keywords: string[];
};

export type NavGroup = {
  label: string;
  items: SectionItem[];
};

export const navGroups: NavGroup[] = [
  {
    label: "开始",
    items: [
      {
        href: "/overview",
        label: "Overview",
        description: "项目定位、适用范围与阅读路径",
        keywords: ["概览", "full protocol", "项目定位"],
      },
      {
        href: "/getting-started",
        label: "Getting Started",
        description: "安装、初始化、提交与验证",
        keywords: ["快速开始", "安装", "pbs", "qsub"],
      },
    ],
  },
  {
    label: "理解系统",
    items: [
      {
        href: "/concepts",
        label: "Concepts",
        description: "四表、slot、contribution、fence 与终态指标",
        keywords: ["概念", "learner", "syncer", "slot", "contribution"],
      },
      {
        href: "/architecture",
        label: "Architecture",
        description: "控制面、数据面、提交流程与终态收敛",
        keywords: ["架构", "sqlite", "filesystem", "leader lease"],
      },
    ],
  },
  {
    label: "训练流程",
    items: [
      {
        href: "/training-flow",
        label: "训练流程总览",
        description: "从初始化到终态的源码阅读地图",
        keywords: ["训练流程", "源码", "调用路径", "walkthrough"],
      },
      {
        href: "/training-flow/normal",
        label: "正常训练",
        description: "Learner cycle、contribution、合并与版本采纳",
        keywords: ["正常训练", "cycle", "contribution", "merge", "adoption"],
      },
      {
        href: "/training-flow/fault-tolerance",
        label: "故障与容错",
        description: "进程失效、发布中断、替换与调度器不确定状态",
        keywords: ["容错", "恢复", "failover", "replacement", "uncertainty"],
      },
      {
        href: "/training-flow/termination",
        label: "停止与终态",
        description: "Drain、终态确认与最终指标原子记账",
        keywords: ["停止", "终态", "drain", "terminal", "hard crash"],
      },
    ],
  },
  {
    label: "运行与开发",
    items: [
      {
        href: "/user-guide",
        label: "User Guide",
        description: "配置、运行、观测、恢复与清理",
        keywords: ["用户指南", "配置", "运维", "恢复", "清理"],
      },
      {
        href: "/reference",
        label: "Reference",
        description: "CLI、配置、Python API 与目录结构",
        keywords: ["参考", "api", "cli", "config", "runpaths"],
      },
    ],
  },
  {
    label: "研究",
    items: [
      {
        href: "/experiments",
        label: "Experiments",
        description: "为实验协议、结果与证据预留",
        keywords: ["实验", "结果", "证据", "benchmark"],
      },
    ],
  },
];

export const allSections = navGroups.flatMap((group) => group.items);

export function sourceUrl(path: string, line?: number): string {
  const anchor = line ? `#L${line}` : "";
  return `${repositoryUrl}/blob/${sourceRevision}/${path}${anchor}`;
}
