"""评审可一键载入的脱敏示例科研日志。"""

from datetime import date, timedelta

from src.database import save_daily_log
from src.summarize import summarize_daily


DEMO_LOGS = [
    """今天看了些图像分类和残差网络相关的综述，主要想确认加深网络以后还能怎么稳定训练。文献里反复提到残差连接，感觉和现在的小论文思路有关系。

把原来的模型代码改了一版，网络层数加深，也接上了残差模块。跑了一轮以后测试集结果比之前好一些，大概从 85% 左右到了 88% 左右。顺手写了个 Python 数据清洗脚本，可以批量读取实验文件。""",
    """继续调整昨天的模型。代码里加了学习率调度器，初始学习率先设成 0.1，训练轮数还是按原来的配置。新策略下收敛速度明显快了，100 个 epoch 左右已经比较稳定，测试准确率接近 89%。

又翻了几篇残差网络的文章，重点看 BatchNorm 放置位置。做了一组基准对比，目前的方法高出大约 3 个百分点。

今天遇到的问题：有些参数组合的结果波动比较大，某一类样本的识别效果也一直偏低，具体原因还不清楚。""",
    """上午主要在做实验室项目的数据采集模块，用 Python 把几个来源的数据读进来并统一格式。小规模测试没什么问题，批量处理时内存涨得比较快。

下午把 BatchNorm 的位置换了一下，又跑了一遍模型，准确率从 89% 多变成了 90% 左右。还批量处理了二十组工况数据，导出了汇总表和几张结果图，不同工况之间差异挺明显。

导师看了当前实验设计，建议增加基准方法，并补一组消融实验。下一步先处理数据模块的内存占用，再把消融实验补起来。""",
    """今天基本都在整理小论文实验部分。写完一版初稿，包含实验设置、数据集、对比结果和消融分析，大约两千字，图表还没有全部放进去。

分别去掉残差连接、BatchNorm 和学习率策略跑了几组实验。三个模块都有影响，其中去掉残差以后下降最明显，大概 4%。重新画了结果图，导出了高分辨率版本。

之前的数据采集脚本改成分批读取以后，内存占用稳定了不少，大规模数据也能跑完。""",
    """补了几组消融和变体对比，把实验部分扩充到接近三千字。独立测试集上的最好结果在 91% 左右，比当前基准高不到 3 个百分点，结果表和原始输出都保存了。

目前的问题是部分误差棒还是比较大，不同随机种子的稳定性需要再确认。导师建议方法部分尽快补齐，汇报时也要把核心改动讲得更直接。

下周准备再跑几组随机种子，完善方法章节，同时继续推进实验室项目后面的模块。""",
    """把这周的代码、图表和实验记录重新核对了一遍，整理了组会汇报，大约十页。主要结果、消融实验和后续安排已经放进去，但个别图的说明还比较简略。

实验配置、随机种子、脚本版本和主要结果文件做了归档，也把导师反馈拆成了几项任务。当前结论主要还是来自有限的测试数据，换到其他场景是否稳定暂时不能确定。""",
]


def load_demo_logs(config, anchor_date=None, analyze=False):
    """写入六条示例；快速入门默认仅导入原文，由用户稍后主动选择引擎分析。"""
    anchor = anchor_date or date.today()
    monday = anchor - timedelta(days=anchor.weekday())
    dates = []
    for offset, raw_text in enumerate(DEMO_LOGS):
        log_date = (monday + timedelta(days=offset)).strftime("%Y-%m-%d")
        summary = summarize_daily(raw_text, config, log_date) if analyze else {
            "main_line": "待分析",
            "directions": {},
            "optimization_points": [],
            "next_plan": [],
            "stats": {"total_directions": 0, "total_points": 0, "direction_ratio": {}},
        }
        save_daily_log(config, log_date, raw_text, summary)
        dates.append(log_date)
    return dates
