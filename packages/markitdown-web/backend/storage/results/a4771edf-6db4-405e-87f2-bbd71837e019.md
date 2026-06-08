年 月 北 京 邮 电 大 学 学 报
2024 8 Aug.2024
第 卷 第 期
47 4 Journal of Beijing University of Posts and Telecommunications Vol.47 No.4
文章编号: DOI
摇 摇 1007鄄5321(2024)04鄄0020鄄09 :10.13190/j.jbupt.2024鄄035
大语言模型时代的人工智能:技术内涵、行业应用与挑战
陈 光, 郭 军
摇 摇 摇
北京邮电大学人工智能学院 北京
( , 100876)
摘要:大语言模型 的出现标志着人工智能 时代的来临 基于海量数据集的预训练 展现出卓越的
(LLM) LLM 。 ,LLM
适应性和创造力 正在成为推动社会发展的关键驱动力 并将在体系化人工智能中扮演重要角色 鉴于既有综述
, , 。
在分析 面临的挑战 关键属性 工程实现等方面的不足 笔者从技术内涵 行业应用和主要挑战三个维度重新
LLM 、 、 , 、
构建探讨框架 重点阐述了 在系统架构 训练策略 模型规模 压缩 多模态融合 提示与规划等技术层面的内
。 LLM 、 、 、 、 、
涵 以及在教育 科研 医疗 金融 司法等领域的应用前景 同时 讨论了 可信性 可控性与安全性的研究现
, 、 、 、 、 。 , LLM 、
状 以及 在技术和社会层面所面临的双重挑战 展望了 在体系化人工智能中的角色定位和研究方向的契
, LLM , LLM
合点 以期为 的研究与应用提供新的视角和思路
, LLM 。
关 键 词: 大语言模型 多模态模型 可信性 可控性 体系化人工智能
摇 摇 ; ; ; ;
中图分类号: 文献标志码:
TP183摇 摇 摇 摇 A
Artificial Intelligence in the Era of Large Language Models
:
Technical Significance Industry Applications and Challenges
, ,
CHEN Guang,摇 GUO Jun
(SchoolofArtificialIntelligence,BeijingUniversityofPostsandTelecommunications,Beijing100876,China)
Abstract
: The emergence of ChatGPT marks the advent of the era of artificial intelligence powered by
large language models (LLM). Based on large鄄scale datasets for pre鄄training, LLMs demonstrate
exceptional adaptability and creativity, becoming a critical driving force in advancing society and playing
a significant role in systematic artificial intelligence. Given the limitations of existent reviews in analyzing
the challenges faced by LLMs, their key attributes, and engineering implementation aspects. The
framework is rediscussed and reconstructed from three dimensions: technical connotations, industry
applications, and major challenges. The focus is on elucidating the connotation on the level of technical
aspects of LLMs, including system architecture, training strategies, model scale, compression,
multimodal fusion, prompting, and planning. It also explores the application prospects in various fields
such as education, scientific research, healthcare, finance, and justice. Additionally, the discussion
covers the current state of research on the reliability, controllability, and security of LLMs, as well as the
dual challenges LLMs face on both technical and societal levels. It envisions the role of LLMs in
systematic artificial intelligence and identifies alignment points in research directions, aiming to provide
new perspectives and ideas for the research and application of LLMs.
Key words
: large language models; multimodal models; trustworthiness; controllability; systematic
artificial intelligence
收稿日期:
2024鄄02鄄28
作者简介:陈 光 男 副教授 硕士生导师 邮箱
摇 (1978—), , , , :chenguang@bupt.edu.cn。

第 期 陈 光等 大语言模型时代的人工智能 技术内涵 行业应用与挑战
4 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 : : 、 21
在 世纪的第 个十年 人工智能领域迎来了 和发展 为了更好地理解 的技术内涵 需要从
摇 摇 21 3 , 。 LLM ,
一场划时代的变革 大模型的兴起 这场变革不 多个角度对其进行深入探讨 本节将重点阐述
——— 。 。
仅标志着技术上的一大飞跃 更为人工智能在各行 在系统架构 预训练与微调策略 模型规模 模
, LLM 、 、 、
各业的应用开辟了新天地 大模型 即大语言模型 型压缩 多模态以及提示与规划等方面的技术特点
。 , 、
[1] 如 和创新之处
(LLM,large language models) , GPT(generative 。
系列 1郾1摇 系统架构
pre鄄trained Transformer) 、 BERT (bidirectional
[2]等 凭借 自 年诞生以来 [3]架构因创新
encoder representations from Transformer) , 2017 ,Transformer
其卓越的语言理解和生成能力 正在重塑人机交互 的注意力机制及出色的并行处理能力 成为 开
, , LLM
的方式和人工智能的使能方式 使其成为发展新质 发的核心 它以编码器 解码器设计取代循环神经
, 。 -
生产力的核心要素 网络 利用自注意力机制有效捕捉序列间的长程依
。 ,
人工智能的概念于 年被正式提出 其发展 赖 编码器通过多头自注意力层深入分析输入序列
1956 , 。
经历了多次起伏与变革 早期的人工智能研究侧重 的内在联系 多层叠加深化了特征提取 解码器增
。 , 。
于规则和逻辑的编程 期望通过明确的指令使机器 加遮蔽机制维持自回归特性 同时结合编码器输出
, , ,
执行特定任务 世纪 年代 机器学习逐渐成 确保信息互动与整合 的高效模型能力
。 20 90 , 。 Transformer
为人工智能研究的热点 进入 世纪后 深度学习 和并行计算促进了众多高性能 的诞生与成就
。 21 , LLM 。
成为人工智能的主要内容 从 [2]到 [4鄄6]系列 再到
。 BERT GPT , T5(text鄄to鄄text
的出现 使人工智能研究和应用发生了划 [7] 架构的应用不仅
LLM , transfer Transformer) ,Transformer
时代的变化 这些模型通过在大规模数据集上进行 极大提升了模型的计算效率 也让数百亿参数级的
。 ,
基于自监督学习的预训练 掌握了丰富的世界知识 语言模型训练成为现实 它们在语言理解 生成 推
, 。 、 、
和语言规则 在多种任务上都展现出了惊人的适应 理等方面展现出了超越人类的能力 推动了人工智
, ,
性和创造性 能在认知智能层面的跨越式发展 强大
。 。 Transformer
具有庞大的体系架构和独特的训练策略 的建模能力和优越的并行性能 为 的发展奠定
LLM , , LLM
随着模型规模的急剧增长 模型压缩成为现实问题 了坚实的基础
, 。 。
同时 多模态 正成为 随着对 架构研究的深入 各种改进
, LLM(MLLM, multimodal LLM) Transformer ,
新的技术潮流 并带来能力的显著扩展和跃升 在 和变体模型纷纷涌现 例如 旨在优化计算效率的
, 。 。 ,
应用端 如何探索 发现和释放 所蕴含的巨大 稀疏注意力机制和增强模型的性能和表达能力的专
, 、 LLM
潜能已成为一个新的重要课题 由此引发了对与 家混合 模块[8]的引入等
, (MoE,mixture鄄of鄄experts) 。
对话时采用的提示和规划策略的大量研究 特别是稀疏门限 等变体模型的出现[9] 为推动
LLM 。 MoE ,
的快速发展也带来了新的挑战 如何确 的发展起到了重要作用
LLM 。 LLM 。
保这些模型的可信性 可控性和安全性 如何解决训 模型架构上的另一个重要进展是多模态模型的
、 ,
练这些模型所需的巨大计算资源和能源消耗 以及 涌现 最新的架构已经可以进行图像 音频等多种
, 。 、
如何应对潜在的伦理和社会问题 都是亟须面对的 模态信息的集成处理 例如
, 。 ,DALL·E2(dreaming of
重要挑战
。 a generative artificial intelligence with latent
笔者重点解读 在系统架构 训练策略 模 能根据文本描述生成相应的图像
LLM 、 、 embeddings 2) 。
型规模 模型压缩 多模态 提示与规划等方面的技 此外 为了减少对海量训练数据的依赖 提高模
、 、 、 , ,
术内涵 以及在教育 科研 医疗 金融和司法等领域 型对知识的把握 一些研究将外部知识库直接整合
, 、 、 、 ,
的行业应用 讨论 在技术层面和社会层面所面 到 中 例 如
, LLM LLM 。 , ERNIE ( enhanced language
临的双重挑战 以及相伴而来的可信性 可控性和安 模型[10]通过
, 、 representation with informative entities)
全性要求 展望 在体系化人工智能中可能扮演 融入知识图谱中的实体和关系 来增强自身的知识
, LLM ,
的主要角色和二者在研究上的共通之处 表现力 这种知识增强型的模型设计 使得语言模
。 。 ,
型对现实世界的理解更加深刻和准确
1摇 技术内涵 。
最近 还出现了将多个 进行整合的架构
, LLM 。
的出现 标志着人工智能技术的重大突破 整合之后 每个模型各司其职 发挥各自的优势 共
LLM , , , ,

北 京 邮 电 大 学 学 报 第 卷
22 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 47
同攻关更复杂的问题 这种协同多智能体架构的出 的自由度 使模型能够处理更复杂的语言任务 并展
。 , ,
现 不仅推动了模型性能的提升 更是向通用人工智 现更高的性能
, , 。
能迈进的一个标志性步伐 另外 数据量对于 的性能也至关重要 随
。 , LLM 。
1郾2摇 预训练与微调策略 着数据量的增加 模型可以更好地捕捉到语言的复
,
预训练和微调方面的技术突破是 获得成 杂性和多样性 从而提高模型的理解和生成能力
LLM , 。
功的一个关键 所采用的大型数据集通过包含各种语言形式
。 LLM 、
在最初阶段 话题和领域的文本 使模型能够更全面地学习语言
,ELMo(embeddings from language ,
[11]和 等模型采用单向语言模型的目标 知识 并具备更好的泛化能力
model) GPT , 。
函数进行预训练 学习到词的通用向量表示后 通过 值得注意的是 模型能力与数据量和模型规模
, , ,
微调来适应具体的下游任务 之间存在着相互影响和平衡的关系 增加数据量可
。 。
[2]模型的出现标志着技术的一个飞跃
以提高模型的泛化能力和鲁棒性 使其更好地适应
BERT 。
,
采用双向掩码语言模型的预训练目标函数
不同的任务和环境 然而 当数据量达到一定程度
BERT ,
。 ,
通过预测上下文中的隐藏词汇获得词向量的双向动
后 进一步增加数据量会使收益逐渐减小 另外 增
, 。 ,
态表示 为众多后续的预训练语言模型奠定了基础
加模型规模可以带来更大的性能提升 但同时也会
, 。
,
[7]等模型将自然语言处理任务视为从文本
增加对数据量的需求
T5
。
到文本的转换问题 利用序列到序列的目标函数将
, 1郾4摇 模型压缩
预训练和微调统一起来 为处理各类自然语言处理
, 庞大的规模带来了对计算资源高需求的
任务提供了新范式 LLM
。 挑战 为了让 能在资源受限的环境下运行 模
之后的模型在模型规模和数据规模上持 。 LLM ,
GPT鄄3 型压缩的需求十分迫切 模型压缩[16]的目标是在
续扩张 这些模型在进行大规模无监督语言建模预 。
。 性能没有感官下降的同时显著减少模型的存储规模
训练的基础上 通过提示学习[12,13]的方式来适应各
, 和计算负担 模型压缩的方法主要包括模型裁剪
种下游任务 使模型能在没有显式微调的情况下适 。 、
, 知识蒸馏 参数量化等
应新任务 、 。
。 模型裁剪[17]通过移除模型中非关键的参数 如
此外 [14]等技术通过在预训练的模型参 ,
,Adapter 那些接近零或对模型输出贡献不大的权重 来降低
数外附加小型的可微调模块 实现了对下游任务的 ,
, 模型的尺度和复杂度
快速适应 显著降低了模型调整的复杂性和计算 。
成本
, 知识蒸馏[18]从一个大型的教师模型向一个小
。
型的学生模型迁移知识 通过将教师模型的输出作
通过自监督预训练方法 语言模型获得了强大 。
,
为目标 学生模型得以学习教师的决策模式 从而获
的语言表示能力和更好的泛化性 而微调或提示学
, ,
。
得类似教师模型的性能
习则进一步提高了模型的适应性 使预训练语言模
。
,
参数量化是指将模型中的浮点数参数转换为低
型能够更加精准地适应特定任务
。
精度的数值表示 如 或 整数 参数量化
如今 提示学习的方法愈发受到重视 因为它可
, 8鄄bit 4鄄bit 。
, ,
可以大幅削减模型的存储需求和计算量 虽然可能
以使 在零样本或少样本的情况下迅速适应新
,
LLM
会引入一些精度损失 但通过合理的量化策略和校
任务 免除了大量标注样本的工作 极大地提升了模
,
, ,
型的实用性和灵活性 准 精度损失是可控的
。 , 。
1郾3摇 模型规模 在实践中 通常会结合多种压缩技术来达到最
,
借助 架构的并行计算优势 不 优效果 常见的做法是 先通过模型裁剪去除多余
LLM Transformer , 。 ,
断扩大模型规模 例如 达到了 亿参 参数 然后利用知识蒸馏来维持性能 最后采用参数
。 GPT鄄3 1 750 , ,
数 [15] 扩大到了 量化进一步压缩模型
,PaLM(pathways language model) 。
亿参数 这些压缩技术 使得 在维持其强大功能的
5400 。 , LLM
参数量的显著增加 可使模型具备更强大的表 同时 变得更加轻便和高效 大大拓宽了应用范围
, , , ,
示能力和学习能力 以更好地捕捉输入文本中的语 使智能手机 物联网设备和云计算服务等多种普通
, 、
义和上下文信息 更大的模型规模还可以提供更多 环境成为应用环境
。 。

第 期 陈 光等 大语言模型时代的人工智能 技术内涵 行业应用与挑战
4 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 : : 、 23
1郾5摇 多模态 种方法 模型不仅能给出答案 还能提供到达答案
, ,
通过集成处理多种数据类型 模态 的 的逻辑路径 对于提高模型透明度和可解释性具
MLLM ( ) ,
模型来统一理解和生成文本 图像 音频等多种信 有重要意义
、 、 。
息 的输入和输出均可以是多模态的 覆盖 相对 提示 规划 [22]是针对更为复杂任务
。 MLLM , “ 冶,“ 冶
各种多媒体相关任务 如图像描述生成 视频理解 的方法 涉及将大任务分解成一系列更小 更易管
, 、 、 。 、
多模态问答等 理的子任务 然后为模型制定一个行动计划来逐一
。 ,
的构建通常涉及三个步骤 第一步是采 完成这些子任务 这种方法特别适用于解决需要多
MLLM , 。
用编码器为每种模态生成数据表示 嵌入 第二 步操作或决策的复杂问题
( ); 。
步是通过一个或多个解码器生成输出 第三步是 上述这些技术进展共同推动了 在各种应
; LLM
在必要时通过多模态推理将一种模态转换为另一 用场景中的有效利用 使其在理解语言 解决问题
, 、
种模态 或者在复杂推理任务中无缝集成多模态 以及生成人类风格的语言方面变得更加高效和
,
数据 精准
。 。
在计算机视觉方面 通过整合视觉信息
,MLLM 2摇 行业应用
和文本信息 极大地提升了机器对图像内容的理解
,
能力和泛化性 能在零样本或小样本情况下识别和 在技术层面取得了突破性进展 展现出卓
, LLM ,
理解未见过的对象或概念 在视觉推理任务中 越的性能和广阔的应用前景 接下来探讨 在
。 , 。 LLM
可使用预训练的视觉模型提取动作等视觉信 教育 科研 医疗 金融 司法等重点领域的应用现状
MLLM 、 、 、 、
息来提高描述能力 和潜力
。 。
在语音识别方面 通过整合语音和文本信息 2郾1摇 教育
, ,
能更准确地识别和转录特定领域的术语和生 在教育领域具有广阔的应用前景 有望对
MLLM LLM ,
僻字词 提高了转录的准确率 使语音识别技术适用 传统的教学模式和学习方式产生深远影响
, , 。 LLM
于更多场景 在教育领域的典型应用包括以下几个方面
。 。
1郾6摇 提示与规划 智能辅导与个性化学习 可以根据学生
。 LLM
上述进展从多方面提高了 的能力 但要充 的学习能力 知识水平和兴趣爱好 提供个性化的学
LLM , 、 ,
分地将能力发挥出来 还需要对模型的对话输入进 习内容推荐和智能辅导服务[23]
, 。
行精心设计 以及开发新的技术来增强模型的理解 教学内容生成与课程设计 可以辅助教
, 。 LLM
和推理能力 为此 提示 和 规划 方法得到了大 师进行教学内容的生成和课程设计 基于海量的教
。 ,“ 冶 “ 冶 。
量的研究和应用 育资源和知识库 能够自动生成教案 课件 习
。 ,LLM 、 、
所谓提示是指通过手动编写或自动优化一段对 题等教学材料 减轻教师的备课负担
, 。
话输入来指导模型完成特定的任务 在设计这些提 作业批改与评估自动化 可以自动批改
。 。 LLM
示时 通常会包括任务描述 定义输入数据的格式 学生的文字作业 如论文 报告等 并给出评分和修
, , , , 、 ,
以及提供一些上下文信息以帮助模型更好地理解任 改建议
。
务 实践表明 提示对于保证模型的输出质量至关 智能写作与阅读助手 可以作为学生的
。 , 。 LLM
重要[19] 写作和阅读助手 提供写作指导和阅读辅导
。 , 。
所涌现的一个能力是上下文学习[20] 这 跨学科知识整合与探究式学习 具备强
LLM 。 。 LLM
一能力是指模型能够从当前给定的上下文中提取信 大的知识整合和逻辑推理能力 可以将不同学科的
,
息并答复相应的问题 利用这一能力 可以通过提 知识进行关联和融合 这为跨学科学习和探究式学
。 , 。
供例文让 学会如何回答特定类型的问题 这 习提供了支持
LLM 。 。
也是提示的一种有效方法 尽管 在教育领域有诸多应用价值 但其在
。 LLM ,
思维链提示 [21]是一种通过在 提示 中加 实践中也面临一些挑战和问题 如学生抄袭 人工智
“ 冶 “ 冶 , 、
入一系列逻辑推理步骤来增强模型理解能力的方 能生成内容的潜在偏见 过度依赖 非英语国
、 LLM、
法 这种方法促进了模型的深入思考 使其在处 家和地区的使用障碍等[1] 未来 教育工作者需要
。 , 。 ,
理需要复杂推理的问题时表现更加出色 通过这 在充分利用 优势的同时 也要注重加强学生的
。 LLM ,

北 京 邮 电 大 学 学 报 第 卷
24 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 47
独立思考能力和学术诚信意识 确保 成为促进 在蛋白质设计和新药发现方面 已经展示
, LLM ,LLM
教育公平和提高教学质量的有益工具 出蛋白质序列处理和结构预测的强大能力 极大地
。 ,
2郾2摇 科研 提升了蛋白质设计的效率和准确性
。
在科学研究领域展现出了巨大的应用潜 2郾4摇 金融
LLM
力 有望成为推动科研进展的重要助力 在金融领域展现出了广阔的应用前景
, 。 LLM 。
在文献综述阶段 可以帮助研究者全面了 可用于从海量金融文本数据中自动提取
,LLM LLM
解特定研究领域的进展情况[24] 在研究思路生成 关键信息 如金融实体 事件 关系等 并进行情感分
。 , 、 、 ,
阶段 展现出了提出有趣科学假设的能力[25] 析和观点挖掘 这有助于金融机构快速洞察市场动
,LLM 。 。
基于对已有研究成果的深入理解 可以通过知 态 把握投资机会
,LLM , 。
识的重组和推理 提出新颖的研究思路和假设 激发
可通过对金融文本数据进行深入分析 识
, ,
LLM ,
研究者的灵感 开拓创新性的研究方向
别潜在的金融风险 并做出预测 这包括对上市公
, 。
, 。
在数据分析阶段 可用于对数据特征进行
司财务报告的分析 以发现财务造假等违规行为 对
,LLM
, ;
自动分析 包括数据探索 可视化和分析结论的推
社交媒体等非结构化数据的分析 以预测市场情绪
, 、
,
导[26] 能够快速识别数据中的模式和趋势 生
和股价走势等
。 LLM ,
。
成直观的可视化图表 并根据分析结果提供洞见和
, 可用于辅助投资决策和组合管理 通过
LLM 。
建议 提高数据分析的效率和质量
, 。 对金融市场的各种信息进行综合分析 可以提
在论文写作阶段 研究者同样可以受益于 ,LLM
, LLM 供投资建议和风险提示 帮助投资者优化投资组合
在科学写作方面的辅助 可以通过多种方式 , ,
。 LLM 控制投资风险
为科学写作提供宝贵的支持 如总结现有内容 润色 。
, 、 可应用于金融欺诈检测和反洗钱领域
文字表达等[27] LLM 。
。 通过对大量金融交易数据进行分析 可以发现
此外 还可以辅助自动化的论文评审过 ,LLM
,LLM 异常交易模式和可疑行为 及时预警潜在的欺诈风
程 包括错误检测 清单验证和候选论文排序等 ,
, 、 险 在反洗钱方面 可协助金融机构进行客户
任务 。 ,LLM
。 尽职调查 识别高风险客户和交易 提高反洗钱的有
尽管 在科研领域取得了这些进展 但要成 , ,
LLM , 效性
为真正有用 值得信赖的科研助手 还有很大的改进 。
、 , 总的来说 正在金融领域展现出巨大的应
空间 一方面 需要进一步提高 生成科学内容 ,LLM
。 , LLM 用潜力 有望成为驱动金融行业变革的重要技术力
的质量 确保其准确性 逻辑性和创新性 另一方面 ,
, 、 ; , 量 但与此同时 在金融领域的应用也面临着
要减少 产生有害幻觉的风险 避免误导研究方 。 ,LLM
LLM , 准确性 安全性 合规性等方面的挑战
向或得出错误结论 、 、 。
。 2郾5摇 司法
2郾3摇 医疗
在法律领域的应用正在蓬勃发展 为法律
在医疗行业 的应用正在开启一场覆盖临 LLM ,
,LLM 专业人士提供了强大的辅助工具
床诊断 治疗护理 医学研究等方面的技术革命[28] 。
、 、 。 近期 众多研究将 应用于法律文档分
在临床诊断方面 将 用于对患者病历 检 , LLM
, LLM 、
查报告和生理参数等进行深入的自然语言处理和整
析[30] 法律判决预测以及法律文书写作[31]等任务
、 。
合医疗大数据的分析 辅助医生快速准确地诊断疾
一项最新研究[32]发现 表现出了强大的法律解
,LLM
,
病并制定治疗方案 释和推理能力 更令人瞩目的是 最新的 模
。 。 , GPT鄄4
在治疗护理方面 的 和 型在模拟律师资格考试中取得了超过人类考生前
,Google Med鄄PaLM 2
的 的成绩
EPFL(魪cole polytechnique F佴d佴rale de Lausanne) 10% 。
等工具展示了在提高临床效率和患者护理 总的来说 已经能够作为法律专业人士的
Meditron ,LLM
水平方面的应用潜力 得力助手 协助他们处理各种法律事务 然而
。 , 。 ,LLM
在医学研究方面 将 用于扫描和综合分 在法律领域的应用也引发了一些法律挑战 如版权
, MLLM ,
析海量的科学论文 识别潜在的药物靶点和功效因 问题 个人信息泄露以及偏见和歧视[33]等 这些问
, 、 ,
素 加速了新药的研发[29] 题亟需在技术发展的同时予以重视和应对
, 。 。

第 期 陈 光等 大语言模型时代的人工智能 技术内涵 行业应用与挑战
4 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 : : 、 25
府标准和法律法规的要求 同时鼓励研究者合作建
3摇 可信性、可控性与安全性研究现状 ,
立安全港 确保安全研究不受利益冲突影响 其次
, 。 ,
3郾1摇 可信性 对 进行定期安全评估和更新 监测新出现的风
LLM ,
在可信性方面面临着诸多挑战 首先 险并及时调整模型策略以适应变化的法规环境和社
LLM 。 ,
可能生成包含歧视 仇恨言论 误导信息等有 会期望 最后 公开发布评估数据集和代码 鼓励研
LLM 、 、 。 , ,
害内容 对个人和社会造成潜在危害 其次 由于训 究界持续探索 安全性的改进措施 推动安全技
, 。 , LLM ,
练数据通常来源于互联网 易继承其中存在的 术的发展和共享
,LLM 。
社会 文化 性别 种族等多维度偏见 导致模型产生
、 、 、 , 4摇 挑战及应对
刻板印象 不公平待遇或错误结论 加剧社会不公
、 , 。
为提升 的可信性 研究者采取了多种策 技术展现出了巨大的潜力和广阔的前景
LLM , LLM 。
略 一方面 通过构建精细的风险分类体系 并采用 然而 伴随着 的快速发展和日益广泛的应用
。 , , , LLM ,
红队测试等方法对模型进行全面的安全性评估[34] 研究者们也不得不正视其在技术和社会层面所面临
,
以识别模型弱点并指导改进 另一方面 研究者探 的诸多挑战 这些挑战不仅限于技术层面 更涉及
。 , 。 ,
索角色扮演与情境模拟 数据增强与对抗性训练等 伦理 法律等社会层面 只有正视并积极应对这些
、 、 。
技术 以检测和减少模型的潜在偏见 提高其在不同 挑战 才能真正造福人类社会
, , ,LLM 。
社会群体视角下的表现 此外 个性化反馈与定制 在技术层面 计算资源瓶颈 训练效率低下 部
。 , , 、 、
化训练也有助于提升模型在特定任务上的可信度 署成本高昂等问题亟需突破 为此 研究者需要在
。 。 ,
3郾2摇 可控性 算法创新 架构优化 分布式训练 高效推理等方面
、 、 、
的可控性挑战主要体现在对复杂场景的 持续发力 绿色人工智能理念的兴起为这一领域指
LLM 。
应对不足以及难以完全遵循人类意图 当处理涉及 明了方向 通过算法和硬件的协同设计 在保证
。 ——— ,
伦理道德 法律规范 敏感话题等复杂场景时 性能的同时最小化能耗 这不仅有利于降低成本
、 、 ,LLM 。 ,
往往难以准确判断和回应 尤其在缺乏明确指令或 更是 走向可持续发展的必由之路
, LLM 。
上下文约束的情况下 容易出现误判或有害输出 数据是 的生命之源 但高质量数据的匮乏
, 。 LLM ,
此外 攻击者可能利用精心设计的输入诱导 生 已成为制约其发展的关键因素 尤其在医疗 法律
, LLM 。 、
成非预期内容 绕过内置的安全机制 等专业领域 隐私保护和知识产权的壁垒使数据获
, 。 ,
为增强 的可控性 研究者提出了多种解决 取难上加难 数据合成技术的进步为缓解数据饥渴
LLM , 。
方案 通过引入辅助 对主模型生成的响应进 提供了新思路 但仍面临着可能引入噪声和偏见的
。 LLM ,
行安全分类和评分 可以为每个风险类别提供详细 风险 未来 高效 可靠的数据增强算法将是研究的
, 。 , 、
的安全性见解 同时 采用数据过滤与预处理策略 重点 同时 少样本学习和零样本学习等技术有望
。 , , 。 ,
如关键词匹配和零样本分类 可以筛选和去除训练 减少对大规模数据的依赖 但如何在小数据上达到
, ,
数据中可能引发危害的提示 此外 强调 需遵 甚至超越大数据训练的效果仍是一个开放的难题
。 , LLM 。
循明确的指导原则和评估框架 确保模型设计与部 泛化能力是衡量 是否具备真正智能的关
, LLM
署符合负责任人工智能的原则 也是提高可控性的 键指标 当前 虽然在特定任务上已显示出超
, 。 LLM
重要举措 人的能力 但面对全新的领域或复杂的语境时往往
。 ,
3郾3摇 安全性 难以适从 究其原因 一方面在于模型缺乏对语言
。 ,
在安全性方面面临隐私泄露 数据合规以 和世界的深层理解 另一方面也暴露了当前 在
LLM 、 , LLM
及对抗攻击[35]等风险 模型可能无意间存储并泄 常识推理 类比思维等高层认知能力上的不足 为
。 、 。
露训练数据中的敏感信息 甚至通过生成模式暴露 了突破这一局限 研究者需要在认知科学 神经科学
, , 、
未公开数据集的内容[34] 此外 在使用过程中 等学科的启发下 开发出更加接近人脑机制的模型
。 ,LLM ,
需要遵守不同国家和地区的法律法规 确保数据处 架构和学习范式 与此同时 构建覆盖更广泛语境
, 。 ,
理和结果输出符合隐私保护和数据安全要求 的高质量数据集将是提升模型鲁棒性的重要举措
。 。
为提升 的安全性 研究者采取了多方面措 在社会层面 伦理和偏见问题成为 应用的
LLM , , LLM
施 首先 开发针对 的基准测试集 以符合政 最大绊脚石 训练数据中的偏见会被模型放大 并
。 , LLM , 。 ,

北 京 邮 电 大 学 学 报 第 卷
26 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 47
在应用中产生难以预估的负面影响 黑盒 的决 毫无疑问 也必将在体系化人工智能中发
。 “ 冶 ,LLM
策过程更是引发了公众对于算法公平性和可解释性 挥决定性作用 从角色上看 它既可以作为体系化
。 ,
的强烈质疑 解决之道在于 加强伦理意识 将伦理 人工智能的一类组件分别发挥专门作用 形成一个
。 , , ,
准则融入模型设计的每个环节 加大力度开展去偏 面向开放场景 复杂环境的超级智能体 也可以作为
; 、 ,
见研究 通过算法创新和数据增强最大限度地消除 基础 通过与外围组件的协同工作实现更加通
, LLM,
偏见 加快可解释人工智能技术突破 赋予模型 自 用的人工智能 从研究上看 体系化人工智能所要
; , “ 。 ,
我解释 的能力 与此同时 行业自律和外部监管 求的可信性 可控性和安全性将主要通过 的相
冶 。 , 、 LLM
并重 共同构建 健康发展的长效机制 关技术和方法实现 体系化人工智能的网络化部署
, LLM 。 。
法律法规是确保 造福社会的重要保障 问题将首先是 的网络化部署问题 体系化人
LLM 。 LLM 。
当前 在数据隐私 知识产权等方面还存在诸 工智能所推动的闭环服务也可基于开发和利用
,LLM 、
多模糊地带 数据主权 模型版权归属等问题亟待 的关键机制 人工反馈强化学习[36]加以研
。 、 LLM ———
厘清 这就要求法律工作者与技术专家通力合作 究和实现
。 , 。
以技术发展为牵引 以伦理为导向 以民意为依归
, , , 参考文献:
加快相关法律法规的制定和完善 唯有法律红线和
。
伦理底线并重 才能在创新与规范的道路上行 [1]摇 KASNECI E, SESSLER K, K譈CHEMANN S, et al.
,LLM
稳致远 ChatGPT for good? On opportunities and challenges of
。
large language models for education[J]. Learning and
5摇 结束语
Individual Differences,2023,103:102274鄄102283.
[2]摇 DEVLIN J, CHANG M W, LEE K, et al. BERT: pre鄄
从 年 问世以来 的发展速
2021 ChatGPT ,LLM
training of deep bidirectional transformers for language
度势如破竹 令人目不暇接 伴随着各种大胆的尝
, 。 understanding[C]椅NAACL HLT 2019鄄2019 Conference
试和探索 的能力边界还会大幅延伸 从而进
,LLM , oftheNorthAmericanChapteroftheAssociationforCom鄄
一步向经济 社会 科技 军事 文化等各个领域强力
、 、 、 、 putational Linguistics: Human Language Technologies
渗透 并产生更多的颠覆性作用
, 。 ProceedingsoftheConference. Stroudsburg:ACL,2019:
同时 所引发的挑战和问题也与日俱增 对价值
4171鄄4186.
, ,
伦理 公平公正 社会信任 社会分工等带来和即将 [3]摇 VASWANI A, SHAZEER N M, PARMAR N, et al.
、 、 、
带来的冲击难以估量 因此 对 的快速成长产 Attention is all you need[C]椅Advances in Neural Infor鄄
。 , LLM
生关切和忧虑是理所当然的 然而 这些关切和忧 mation Processing Systems30 (NIPS2017). New York:
。 ,
虑不应也不能阻挡 的发展 从 的本质属 Curran Associates,2017:5998鄄6008.
LLM 。 LLM
性和技术特征来看 人类社会一定能够将其始终置 [4]摇 FLORIDI L, CHIRIATTI M. GPT鄄3: its nature, scope,
,
limits, and consequences[J]. Minds and Machines,
于正确的发展道路上 为自身带来更多福祉
, 。 2020,30:681鄄694.
展望 的下一步发展趋势 笔者认为 伴随
LLM , , [5]摇 OUYANG L, WU J, JIANG X, et al. Training language
着各种大胆的尝试和探索 的能力边界还会大
,LLM models to follow instructions with human feedback[C]椅
幅延伸 从而进一步向经济 社会 科技 军事 文化
, 、 、 、 、 Advances in Neural Information Processing Systems 35
等各个领域强力渗透 并产生更多的颠覆性作用
, 。 (NeurIPS2022). New York: Curran Associates, 2022:
眼下来看 多专家混合 架构正在成为新的
27730鄄27744.
, LLM
潮流 其中的路由机制是一个研究热点 智能 [6]摇 QIN C W, ZHANG A, ZHANG Z S, et al. Is ChatGPT
, 。 LLM
体机器人领域已成为统领性技术 不仅极大地提高 a general鄄purpose natural language processing task
,
了机器人感知 判断 规划和决策等能力 还通过支 solver? [C]椅Proceedings of the 2023 Conference on
、 、 ,
撑主动视觉 主动听觉 主动触觉 自主抓取 自主行 Empirical Methods in Natural Language Processing.
、 、 、 、
走等关键要素成为促进具身智能发展的主要动力 Stroudsburg: ACL,2023:1339鄄1384.
。
[7]摇 RAFFEL C, SHAZEER N M, ROBERTS A, et al.
人工智能科学正成为科学研究的一个新范式 其在
, Exploring the limits of transfer learning with a unified
蛋白质结构预测 气象预测 新药发现等方面的惊人
、 、 text鄄to鄄text transformer[J]. Journal of Machine Learning
进展预示着不可估量的发展前景
。 Research,2019,21(140):1鄄67.

第 期 陈 光等 大语言模型时代的人工智能 技术内涵 行业应用与挑战
4 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 摇 : : 、 27
[8]摇 DU N, HUANG Y P, DAI A M, et al. GLaM: efficient IEEE/CVF Conference on Computer Vision and Pattern
scaling of language models with mixture鄄of鄄experts[C]椅 Recognition (CVPR). Los Alamitos: IEEE Computer
Proceedings of the 39th International Conference on Society,2023:16091鄄16101.
Machine Learning (ICML 2022). New York: PMLR, [18]摇 GOU J P, YU B S, MAYBANK S J, et al. Knowledge
2022:5547鄄5569. distillation: a survey[J]. International Journal of Com鄄
[9]摇 SHAZEER N, MIRHOSEINI A, MAZIARZ K, et al. puter Vision,2021,129(6):1789鄄1819.
Outrageously large neural networks: the sparsely鄄gated [19]摇 CLAVI魪 B, CICEU A, NAYLOR F, et al. Large lan鄄
mixture鄄of鄄experts layer[C]椅5th International Confe鄄 guage models in the workplace: a case study on prompt
rence onLearningRepresentations(ICLR2017) 鄄Confe鄄 engineeringforjobtypeclassification[C]椅NaturalLan鄄
rence TrackProceedings. NewYork:ICLR,2017:2035鄄 guage Processing and Information Systems. Cham:
2054. Springer Nature Switzerland,2023:3鄄17.
[10]摇 ZHANG Z Y, HAN X, LIU Z Y, et al. ERNIE: [20]摇 BROWN T B, MANN B, RYDER N, et al. Language
enhanced language representation with informative models are few鄄shot learners[C]椅Advances in Neural
entities[C]椅ACL2019鄄57thAnnualMeetingoftheAs鄄 Information Processing Systems 33 (NeurIPS 2020).
sociation for Computational Linguistics. Stroudsburg: New York: Curran Associates,2020:1877鄄1901.
ACL,2019:1441鄄1451. [21]摇 WEIJ,WANGXZ,SCHUURMANSD,etal. Chainof
[11]摇 PETERS M E, NEUMANN M, IYYER M, et al. Deep thought prompting elicits reasoning in large language
contextualized word representations[C]椅Proceedings of models[C]椅AdvancesinNeuralInformationProcessing
the 2018 Conference of the North American Chapter of Systems35 (NeurIPS2022). New York: Curran Asso鄄
the Association for Computational Linguistics: Human ciates,2022:24824鄄24837.
Language Technologies. Stroudsburg: ACL, 2018: [22]摇 SONG C H, WU J M, WASHINGTON C, et al. LLM鄄
2227鄄2237. Planner: few鄄shot grounded planning for embodied
[12]摇 LESTER B,AL鄄RFOUR,CONSTANTN. Thepowerof agents with large language models[C]椅Proceedings of
scale for parameter鄄efficient prompt tuning[C]椅Pro鄄 the IEEE/CVF International Conference on Computer
ceedings of the 2021 Conference on Empirical Methods Vision (ICCV). Piscataway, NJ: IEEE Press, 2022:
in Natural Language Processing. Stroudsburg: ACL, 2986鄄2997.
2021:3045鄄3059. [23]摇 KAMALOV F, CALONG D S, GURRIB I. New era of
[13]摇 TANG T Y, LI J Y, ZHAO W X, et al. Context鄄 artificial intelligence in education: towards a sustainable
tuning: learning contextualized prompts for natural multifaceted revolution [ J]. Sustainability, 2023,
language generation [C] 椅 Proceedings of the 29th 15(16):12451鄄12486.
International Conference on Computational Linguistics. [24]摇 AYDIN 魻, KARAARSLAN E. OpenAI ChatGPT gene鄄
New York: International Committee on Computational rated literature review: digital twin in healthcare[J].
Linguistics,2022:6340鄄6354. Emerging Computer Technologies,2022:22鄄31.
[14]摇 HOULSBY N, GIURGIU A, JASTRZ覶BSKI S, et al. [25]摇 PARK Y J, KAPLAN D, REN Z C, et al. Can Chat鄄
Parameter鄄efficient transfer learning for NLP[C] 椅 GPT be used to generate scientific hypotheses? [J].
Proceedings of the 36th International Conference on Journal of Materiomics,2024,10(3):578鄄584.
MachineLearning. NewYork:PMLR,2019:2790鄄2799. [26]摇 CHENGLY,LIXX,BINGLD. IsGPT鄄4agooddata
[15]摇 CHOWDHERY A, NARANG S, DEVLIN J, et al. analyst? [C]椅Findings of the Association for Compu鄄
PaLM: scaling language modeling with pathways[J]. tational Linguistics (EMNLP 2023). Stroudsburg:
Journal of Machine Learning Research, 2023, ACL,2023:9496鄄9514.
24(240):1鄄113. [27]摇 BURUK O. AcademicwritingwithGPT鄄3郾5:reflections
[16]摇 DENG B L,LIGQ,HANS,etal. Modelcompression on practices, efficacy and transparency[C]椅Mindtrek
and hardware acceleration for neural networks: a com鄄 23: Proceedings of the 26th International Academic
prehensive survey[J]. Proceedings of the IEEE,2020, Mindtrek Conference. New York: ACM Press, 2023:
108(4):485鄄532. 144鄄153.
[17]摇 FANG G F, MA X Y, SONG M L, et al. DepGraph: [28]摇 HE K, MAO R, LIN Q, et al. A survey of large lan鄄
towards any structural pruning[C]椅Proceedings of the guagemodelsforhealthcare:fromdata,technology,and

|     |     |     |     |     |     | 北 京 邮 | 电 大 | 学 学 报 |             |             | 第 卷      |
| --- | --- | --- | --- | --- | --- | ----- | --- | ----- | ----------- | ----------- | -------- |
| 28  |     |     |     |     |     |       |     | 摇 摇   | 摇 摇 摇 摇 摇 摇 | 摇 摇 摇 摇 摇 摇 | 摇 摇 摇 47 |
applications to accountability and Ethics [EB/OL]. [33]摇 ABID A, FAROOQI M, ZOU J. Persistent anti鄄muslim
(2023鄄10鄄09) [2024鄄04鄄15]. https: 椅doi. org/10. bias in large language models[C]椅AIES 21: Procee鄄
48550/arXiv.2310.05694. dings of the 2021 AAAI/ACM Conference on AI, Eth鄄
[29]摇 NARGANES鄄CARL魷N D, CROWTHER D J, PEAR鄄 ics, and Society. New York: ACM Press, 2021: 298鄄
|     | SON | E   | R. A publication鄄wide |     | association | study |     | 306. |     |     |     |
| --- | --- | --- | --------------------- | --- | ----------- | ----- | --- | ---- | --- | --- | --- |
(PWAS), historical language models to prioritise novel [34]摇 PEREZ E, HUANG S, SONG F, et al. Red teaming
therapeutic drug targets[J]. Scientific Reports, 2023, language models with language models[C]椅Procee鄄
13(1):8366鄄8385. dings of the 2022 Conference on Empirical Methods in
[30]摇 BLAIR鄄STANEK A, HOLZENBERGER N, VAN DUR鄄 Natural LanguageProcessing. Stroudsburg:ACL,2022:
|     | ME  | B. Can | GPT鄄3 perform | statutory | reasoning? | [C]椅 |     | 3419鄄3448. |     |     |     |
| --- | --- | ------ | ------------- | --------- | ---------- | ---- | --- | ---------- | --- | --- | --- |
19th International Conference on Artificial Intelligence [35]摇 WEI A, HAGHTALAB N, STEINHARDT J. Jailbro鄄
andLaw(ICAIL2023). NewYork:ACMPress,2023: ken: how does LLM safety training fail? [C] 椅
|     | 22鄄31. |     |     |     |     |     |     | Advances | in Neural Information | Processing | Systems 36 |
| --- | ------ | --- | --- | --- | --- | --- | --- | -------- | --------------------- | ---------- | ---------- |
[31]摇 CHOI J H, HICKMAN K E, MONAHAN A, et al. (NeurIPS2023). NewYork:CurranAssociates,2023:
ChatGPT goes to law school[J]. Journal of Legal Edu鄄 80079鄄80110.
cation,2022,71:387鄄403. [36]摇 CHRISTIANOPF,LEIKE J, BROWN T B, et al. Deep
[32]摇 NAY J. Law informs code: a legal informatics approach reinforcement learning from human preferences[C] 椅
to aligning artificial intelligence with humans[J]. Advances in Neural Information Processing Systems 30.
Northwestern Journal of Technology and Intellectual New York: Curran Associates,2017:4302鄄4310.
Property,2022,20:309鄄374.
詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬詬
| (上接第 |     | 页)  |     |     |     |     |     |     |     |     |     |
| ---- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
19
|     | 刘建强 | 卢为党 | 黄国兴 | 等   | 基于深度学习的互联 |     |     |     |     |     |     |
| --- | --- | --- | --- | --- | --------- | --- | --- | --- | --- | --- | --- |
[28]摇 , , , . FENG W J, XIONG A. Collaborative filtering recom鄄
|     | 网虚假信息识别研究 |     |     | 情报工程 |     |     |     |     |     |     |     |
| --- | --------- | --- | --- | ---- | --- | --- | --- | --- | --- | --- | --- |
[J]. , 2022, 8(5): mendation algorithm based on news timeliness[J].
|     | 86鄄100. |      |         |       |         |                 |     | Computer | Systems & Applications,2018,27(5):193鄄 |             |     |
| --- | ------- | ---- | ------- | ----- | ------- | --------------- | --- | -------- | -------------------------------------- | ----------- | --- |
|     | LIU     | J Q, | LU W D, | HUANG | G X, et | al. Identifying |     | 197.     |                                        |             |     |
|     |         |      |         |       |         |                 |     | 张勇 李丹丹   | 韩璐 等                                   | 隐私保护的群体感知数据 |     |
Internet fake information based on deep learning[J]. [30]摇 , , , .
|     |     |     |     |     |     |     |     | 交易算法 | 通信学报 |     |     |
| --- | --- | --- | --- | --- | --- | --- | --- | ---- | ---- | --- | --- |
Technology Intelligence Engineering, 2022, 8(5): 86鄄 [J]. ,2022,43(5):1鄄13.
|       | 100. |         |                    |                      |     |     |     | ZHANG Y,                        | LI D D, HAN  | L, et al. Privacy鄄protected |            |
| ----- | ---- | ------- | ------------------ | -------------------- | --- | --- | --- | ------------------------------- | ------------ | --------------------------- | ---------- |
|       | 冯文杰  |         | 熊翱 基于新闻时效性的协同过滤推荐算 |                      |     |     |     |                                 |              |                             |            |
| [29]摇 |      | ,       | .                  |                      |     |     |     | crowd鄄sensed                    | data trading | algorithm[J].               | Journal of |
|       | 法    | 计算机系统应用 |                    |                      |     |     |     |                                 |              |                             |            |
|       |      | [J].    |                    | ,2018,27(5):193鄄197. |     |     |     | Communications,2022,43(5):1鄄13. |              |                             |            |