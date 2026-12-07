"""Independent Risk of Bias (RoB) assessment engine.

Implements methodologically faithful instruments separated from Data Extraction:
- Cochrane RoB 2 (2019) for randomized trials (outcome-specific, signaling questions,
  deterministic suggestion algorithm that never replaces researcher judgment)
- Mixed Methods Appraisal Tool (MMAT 2018) with 5 study design categories
- Newcastle-Ottawa Scale (NOS) with separate Cohort and Case-Control variants

Enforces True Blind Mode, per-question/domain disagreement detection (unmatched answers),
explicit manual consolidation (Owner/Review Admin), partial save vs strict Complete
validation, and full provenance export (CSV/JSON).
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from typing import Any

from crivo.db import json_dumps, json_loads, new_id, utc_now_iso
from crivo.parsers import sanitize_csv_cell
from crivo.models import (
    ArticleRobView,
    RobAssessmentRecord,
    RobAssessmentStatus,
    RobCategoryDef,
    RobDomainDef,
    RobDomainJudgment,
    RobExportResult,
    RobInstrumentKey,
    RobInstrumentSpec,
    RobOptionDef,
    RobQuestionDef,
    RobResponseInput,
    RobResponseRecord,
    RobSubmitRequest,
    RobSummaryItem,
    RobUnmatchedAnswer,
)

# ---------------------------------------------------------------------------
# Instrument Definitions & Licensing Metadata
# ---------------------------------------------------------------------------

_ROB2_OPTIONS = [
    RobOptionDef(value="Y", label="Yes", label_pt="Sim"),
    RobOptionDef(value="PY", label="Probably yes", label_pt="Provavelmente sim"),
    RobOptionDef(value="PN", label="Probably no", label_pt="Provavelmente não"),
    RobOptionDef(value="N", label="No", label_pt="Não"),
    RobOptionDef(value="NI", label="No information", label_pt="Sem informação"),
    RobOptionDef(value="NA", label="Not applicable", label_pt="Não aplicável"),
]

_ROB2_CORE_OPTIONS = [o for o in _ROB2_OPTIONS if o.value != "NA"]

_MMAT_OPTIONS = [
    RobOptionDef(value="Yes", label="Yes", label_pt="Sim", score=1.0),
    RobOptionDef(value="No", label="No", label_pt="Não", score=0.0),
    RobOptionDef(value="Can't tell", label="Can't tell", label_pt="Não é possível afirmar", score=0.0),
]

_NOS_BINARY_OPTIONS = [
    RobOptionDef(value="star", label="Meets criterion (★ 1 star)", label_pt="Atende ao critério (★ 1 estrela)", score=1.0),
    RobOptionDef(value="no_star", label="Does not meet criterion (0 stars)", label_pt="Não atende ao critério (0 estrelas)", score=0.0),
]

_NOS_COMPARABILITY_OPTIONS = [
    RobOptionDef(value="2_stars", label="Controls for most important + additional factor (★★ 2 stars)", label_pt="Controla fator principal + adicional (★★ 2 estrelas)", score=2.0),
    RobOptionDef(value="1_star", label="Controls for most important factor only (★ 1 star)", label_pt="Controla apenas fator principal (★ 1 estrela)", score=1.0),
    RobOptionDef(value="0_stars", label="No comparability control (0 stars)", label_pt="Sem controle de comparabilidade (0 estrelas)", score=0.0),
]

_ALGORITHM_DISCLAIMER_EN = (
    "Algorithmic judgments are methodological suggestions derived from signaling responses "
    "and do NOT replace the researcher's independent clinical/methodological judgment."
)
_ALGORITHM_DISCLAIMER_PT = (
    "Os julgamentos sugeridos pelo algoritmo são auxílios metodológicos derivados das respostas "
    "sinalizadoras e NÃO substituem a avaliação final do pesquisador."
)

ROB2_SPEC = RobInstrumentSpec(
    id="rob2_v2019",
    instrument_key="rob2",
    name="Cochrane Risk of Bias 2 (RoB 2) — Randomized Trials",
    version="2019-08-22",
    reference_citation=(
        "Sterne JAC, Savović J, Page MJ, et al. RoB 2: a revised tool for assessing "
        "risk of bias in randomised trials. BMJ 2019; 366:l4898."
    ),
    license_note="CC BY-NC 4.0 — Cochrane RoB 2 guidance (academic/non-commercial attribution).",
    adopted_at="2026-12-06",
    algorithm_disclaimer=_ALGORITHM_DISCLAIMER_EN,
    algorithm_disclaimer_pt=_ALGORITHM_DISCLAIMER_PT,
    requires_outcome=True,
    requires_study_category=False,
    overall_options=["Low risk", "Some concerns", "High risk"],
    domains=[
        RobDomainDef(
            id="D1",
            title="Domain 1: Bias arising from the randomization process",
            title_pt="Domínio 1: Viés decorrente do processo de randomização",
            questions=[
                RobQuestionDef(
                    id="1.1",
                    domain_id="D1",
                    prompt="Was the allocation sequence random?",
                    prompt_pt="A sequência de alocação foi aleatória?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="1.2",
                    domain_id="D1",
                    prompt="Was the allocation sequence concealed until participants were enrolled and assigned to interventions?",
                    prompt_pt="A sequência de alocação foi sigilosa até o recrutamento e alocação dos participantes?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="1.3",
                    domain_id="D1",
                    prompt="Did baseline differences between intervention groups suggest a problem with the randomization process?",
                    prompt_pt="Diferenças na linha de base entre grupos sugerem problema no processo de randomização?",
                    options=_ROB2_CORE_OPTIONS,
                ),
            ],
        ),
        RobDomainDef(
            id="D2",
            title="Domain 2: Bias due to deviations from intended interventions (assignment)",
            title_pt="Domínio 2: Viés devido a desvios das intervenções pretendidas (atribuição)",
            questions=[
                RobQuestionDef(
                    id="2.1",
                    domain_id="D2",
                    prompt="Were participants aware of their assigned intervention during the trial?",
                    prompt_pt="Os participantes tinham ciência da intervenção atribuída durante o ensaio?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="2.2",
                    domain_id="D2",
                    prompt="Were carers and people delivering the interventions aware of participants' assigned intervention?",
                    prompt_pt="Os cuidadores/aplicadores tinham ciência da intervenção atribuída?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="2.3",
                    domain_id="D2",
                    prompt="If Y/PY/NI to 2.1 or 2.2: Were there deviations from the intended intervention that arose because of the trial context?",
                    prompt_pt="Se Y/PY/NI em 2.1 ou 2.2: Houve desvios da intervenção pretendida decorrentes do contexto do ensaio?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 2.1 or 2.2 is Y, PY, or NI",
                    conditional_note_pt="Obrigatória se 2.1 ou 2.2 for Y, PY ou NI",
                ),
                RobQuestionDef(
                    id="2.4",
                    domain_id="D2",
                    prompt="If Y/PY to 2.3: Were these deviations likely to have affected the outcome?",
                    prompt_pt="Se Y/PY em 2.3: Esses desvios provavelmente afetaram o desfecho?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 2.3 is Y or PY",
                    conditional_note_pt="Obrigatória se 2.3 for Y ou PY",
                ),
                RobQuestionDef(
                    id="2.5",
                    domain_id="D2",
                    prompt="If Y/PY/NI to 2.4: Were these deviations from intended intervention balanced between groups?",
                    prompt_pt="Se Y/PY/NI em 2.4: Esses desvios foram balanceados entre os grupos?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 2.4 is Y, PY, or NI",
                    conditional_note_pt="Obrigatória se 2.4 for Y, PY ou NI",
                ),
                RobQuestionDef(
                    id="2.6",
                    domain_id="D2",
                    prompt="Was an appropriate analysis used to estimate the effect of assignment to intervention (e.g., ITT/mITT)?",
                    prompt_pt="Foi usada análise apropriada para estimar o efeito da atribuição à intervenção (ex.: ITT/mITT)?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="2.7",
                    domain_id="D2",
                    prompt="If N/PN/NI to 2.6: Was there potential for a substantial impact on the result of the failure to analyse participants in the group to which they were randomized?",
                    prompt_pt="Se N/PN/NI em 2.6: Houve potencial impacto substancial por falha em analisar no grupo randomizado?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 2.6 is N, PN, or NI",
                    conditional_note_pt="Obrigatória se 2.6 for N, PN ou NI",
                ),
            ],
        ),
        RobDomainDef(
            id="D3",
            title="Domain 3: Bias due to missing outcome data",
            title_pt="Domínio 3: Viés devido a dados de desfecho ausentes",
            questions=[
                RobQuestionDef(
                    id="3.1",
                    domain_id="D3",
                    prompt="Were data for this outcome available for all, or nearly all, participants randomized?",
                    prompt_pt="Os dados deste desfecho estavam disponíveis para todos ou quase todos os participantes randomizados?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="3.2",
                    domain_id="D3",
                    prompt="If N/PN/NI to 3.1: Is there evidence that the result was not biased by missing outcome data?",
                    prompt_pt="Se N/PN/NI em 3.1: Há evidência de que o resultado não foi enviesado por dados ausentes?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 3.1 is N, PN, or NI",
                    conditional_note_pt="Obrigatória se 3.1 for N, PN ou NI",
                ),
                RobQuestionDef(
                    id="3.3",
                    domain_id="D3",
                    prompt="If N/PN to 3.2: Could missingness in the outcome depend on its true value?",
                    prompt_pt="Se N/PN em 3.2: A ausência de dados poderia depender do valor verdadeiro do desfecho?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 3.2 is N or PN",
                    conditional_note_pt="Obrigatória se 3.2 for N ou PN",
                ),
                RobQuestionDef(
                    id="3.4",
                    domain_id="D3",
                    prompt="If Y/PY/NI to 3.3: Is it likely that missingness in the outcome depended on its true value?",
                    prompt_pt="Se Y/PY/NI em 3.3: É provável que a ausência de dados tenha dependido do valor verdadeiro?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 3.3 is Y, PY, or NI",
                    conditional_note_pt="Obrigatória se 3.3 for Y, PY ou NI",
                ),
            ],
        ),
        RobDomainDef(
            id="D4",
            title="Domain 4: Bias in measurement of the outcome",
            title_pt="Domínio 4: Viés na mensuração do desfecho",
            questions=[
                RobQuestionDef(
                    id="4.1",
                    domain_id="D4",
                    prompt="Was the method of measuring the outcome inappropriate?",
                    prompt_pt="O método de mensuração do desfecho foi inadequado?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="4.2",
                    domain_id="D4",
                    prompt="Could measurement or ascertainment of the outcome have differed between intervention groups?",
                    prompt_pt="A mensuração ou verificação do desfecho pode ter diferido entre os grupos?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="4.3",
                    domain_id="D4",
                    prompt="If N/PN/NI to 4.1 and 4.2: Were outcome assessors aware of the intervention received by study participants?",
                    prompt_pt="Se N/PN/NI em 4.1 e 4.2: Os avaliadores do desfecho conheciam a intervenção recebida?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 4.1 and 4.2 are N, PN, or NI",
                    conditional_note_pt="Obrigatória se 4.1 e 4.2 forem N, PN ou NI",
                ),
                RobQuestionDef(
                    id="4.4",
                    domain_id="D4",
                    prompt="If Y/PY/NI to 4.3: Could assessment of the outcome have been influenced by knowledge of intervention received?",
                    prompt_pt="Se Y/PY/NI em 4.3: A avaliação do desfecho poderia ter sido influenciada pelo conhecimento da intervenção?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 4.3 is Y, PY, or NI",
                    conditional_note_pt="Obrigatória se 4.3 for Y, PY ou NI",
                ),
                RobQuestionDef(
                    id="4.5",
                    domain_id="D4",
                    prompt="If Y/PY/NI to 4.4: Is it likely that assessment of the outcome was influenced by knowledge of intervention received?",
                    prompt_pt="Se Y/PY/NI em 4.4: É provável que a avaliação do desfecho tenha sido influenciada pelo conhecimento da intervenção?",
                    options=_ROB2_OPTIONS,
                    required=False,
                    conditional_note="Required if 4.4 is Y, PY, or NI",
                    conditional_note_pt="Obrigatória se 4.4 for Y, PY ou NI",
                ),
            ],
        ),
        RobDomainDef(
            id="D5",
            title="Domain 5: Bias in selection of the reported result",
            title_pt="Domínio 5: Viés na seleção do resultado relatado",
            questions=[
                RobQuestionDef(
                    id="5.1",
                    domain_id="D5",
                    prompt="Were the data that produced this result analysed in accordance with a pre-specified analysis plan finalized before unblinded outcome data were available?",
                    prompt_pt="Os dados que produziram este resultado foram analisados conforme plano pré-especificado antes do descegamento?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="5.2",
                    domain_id="D5",
                    prompt="Is the numerical result being assessed likely to have been selected on the basis of the results from multiple eligible outcome measurements?",
                    prompt_pt="O resultado numérico avaliado provavelmente foi selecionado dentre múltiplas medidas elegíveis do desfecho?",
                    options=_ROB2_CORE_OPTIONS,
                ),
                RobQuestionDef(
                    id="5.3",
                    domain_id="D5",
                    prompt="Is the numerical result being assessed likely to have been selected on the basis of the results from multiple eligible analyses of the data?",
                    prompt_pt="O resultado numérico avaliado provavelmente foi selecionado dentre múltiplas análises elegíveis dos dados?",
                    options=_ROB2_CORE_OPTIONS,
                ),
            ],
        ),
    ],
)

_MMAT_SCREENING_DOMAIN = RobDomainDef(
    id="SCREEN",
    title="Screening Questions (all study categories)",
    title_pt="Perguntas de Triagem (todas as categorias)",
    questions=[
        RobQuestionDef(
            id="S1",
            domain_id="SCREEN",
            prompt="Are there clear research questions?",
            prompt_pt="Há questões de pesquisa claras?",
            options=_MMAT_OPTIONS,
        ),
        RobQuestionDef(
            id="S2",
            domain_id="SCREEN",
            prompt="Do the collected data allow to address the research questions?",
            prompt_pt="Os dados coletados permitem responder às questões de pesquisa?",
            options=_MMAT_OPTIONS,
        ),
    ],
)

MMAT_SPEC = RobInstrumentSpec(
    id="mmat_v2018",
    instrument_key="mmat",
    name="Mixed Methods Appraisal Tool (MMAT)",
    version="2018",
    reference_citation=(
        "Hong QN, Pluye P, Fàbregues S, et al. Mixed Methods Appraisal Tool (MMAT), version 2018. "
        "Registration of Copyright (#1148552), Canadian Intellectual Property Office."
    ),
    license_note="Free for academic and research use with attribution (Hong et al., 2018).",
    adopted_at="2026-12-06",
    algorithm_disclaimer=_ALGORITHM_DISCLAIMER_EN,
    algorithm_disclaimer_pt=_ALGORITHM_DISCLAIMER_PT,
    requires_outcome=False,
    requires_study_category=True,
    overall_options=[
        "High methodological quality (5/5)",
        "Moderate-high quality (4/5)",
        "Moderate quality (3/5)",
        "Low methodological quality (<3/5)",
        "Screening failed",
    ],
    categories=[
        RobCategoryDef(
            key="qualitative",
            label="1. Qualitative",
            label_pt="1. Qualitativo",
            domains=[
                _MMAT_SCREENING_DOMAIN,
                RobDomainDef(
                    id="CAT1",
                    title="Category 1: Qualitative Studies",
                    title_pt="Categoria 1: Estudos Qualitativos",
                    questions=[
                        RobQuestionDef(id="1.1", domain_id="CAT1", prompt="Is the qualitative approach appropriate to answer the research question?", prompt_pt="A abordagem qualitativa é apropriada para responder à questão de pesquisa?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="1.2", domain_id="CAT1", prompt="Are the qualitative data collection methods adequate to address the research question?", prompt_pt="Os métodos de coleta de dados qualitativos são adequados à questão de pesquisa?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="1.3", domain_id="CAT1", prompt="Are the findings adequately derived from the data?", prompt_pt="Os achados são adequadamente derivados dos dados?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="1.4", domain_id="CAT1", prompt="Is the interpretation of results sufficiently substantiated by data?", prompt_pt="A interpretação dos resultados é suficientemente fundamentada pelos dados?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="1.5", domain_id="CAT1", prompt="Is there coherence between qualitative data sources, collection, analysis and interpretation?", prompt_pt="Há coerência entre fontes de dados qualitativos, coleta, análise e interpretação?", options=_MMAT_OPTIONS),
                    ],
                ),
            ],
        ),
        RobCategoryDef(
            key="quantitative_rct",
            label="2. Quantitative Randomized Controlled Trials",
            label_pt="2. Quantitativo — Ensaios Clínicos Randomizados",
            domains=[
                _MMAT_SCREENING_DOMAIN,
                RobDomainDef(
                    id="CAT2",
                    title="Category 2: Quantitative Randomized Controlled Trials",
                    title_pt="Categoria 2: Ensaios Clínicos Randomizados",
                    questions=[
                        RobQuestionDef(id="2.1", domain_id="CAT2", prompt="Is randomization appropriately performed?", prompt_pt="A randomização foi realizada apropriadamente?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="2.2", domain_id="CAT2", prompt="Are the groups comparable at baseline?", prompt_pt="Os grupos são comparáveis na linha de base?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="2.3", domain_id="CAT2", prompt="Are there complete outcome data?", prompt_pt="Os dados de desfecho são completos?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="2.4", domain_id="CAT2", prompt="Are outcome assessors blinded to the intervention provided?", prompt_pt="Os avaliadores de desfecho são cegos quanto à intervenção fornecida?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="2.5", domain_id="CAT2", prompt="Did the participants adhere to the assigned intervention?", prompt_pt="Os participantes aderiram à intervenção atribuída?", options=_MMAT_OPTIONS),
                    ],
                ),
            ],
        ),
        RobCategoryDef(
            key="quantitative_non_randomized",
            label="3. Quantitative Non-Randomized",
            label_pt="3. Quantitativo Não Randomizado",
            domains=[
                _MMAT_SCREENING_DOMAIN,
                RobDomainDef(
                    id="CAT3",
                    title="Category 3: Quantitative Non-Randomized Studies",
                    title_pt="Categoria 3: Estudos Quantitativos Não Randomizados",
                    questions=[
                        RobQuestionDef(id="3.1", domain_id="CAT3", prompt="Are the participants representative of the target population?", prompt_pt="Os participantes são representativos da população-alvo?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="3.2", domain_id="CAT3", prompt="Are measurements appropriate regarding both the outcome and intervention (or exposure)?", prompt_pt="As mensurações são apropriadas para desfecho e intervenção/exposição?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="3.3", domain_id="CAT3", prompt="Are there complete outcome data?", prompt_pt="Os dados de desfecho são completos?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="3.4", domain_id="CAT3", prompt="Are the confounders accounted for in the design and analysis?", prompt_pt="Os fatores de confusão foram considerados no desenho e na análise?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="3.5", domain_id="CAT3", prompt="During the study period, is the intervention administered (or exposure occurred) as intended?", prompt_pt="Durante o estudo, a intervenção/exposição ocorreu conforme pretendido?", options=_MMAT_OPTIONS),
                    ],
                ),
            ],
        ),
        RobCategoryDef(
            key="quantitative_descriptive",
            label="4. Quantitative Descriptive",
            label_pt="4. Quantitativo Descritivo",
            domains=[
                _MMAT_SCREENING_DOMAIN,
                RobDomainDef(
                    id="CAT4",
                    title="Category 4: Quantitative Descriptive Studies",
                    title_pt="Categoria 4: Estudos Quantitativos Descritivos",
                    questions=[
                        RobQuestionDef(id="4.1", domain_id="CAT4", prompt="Is the sampling strategy relevant to address the research question?", prompt_pt="A estratégia de amostragem é relevante para a questão de pesquisa?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="4.2", domain_id="CAT4", prompt="Is the sample representative of the target population?", prompt_pt="A amostra é representativa da população-alvo?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="4.3", domain_id="CAT4", prompt="Are the measurements appropriate?", prompt_pt="As mensurações são apropriadas?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="4.4", domain_id="CAT4", prompt="Is the risk of nonresponse bias low?", prompt_pt="O risco de viés de não resposta é baixo?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="4.5", domain_id="CAT4", prompt="Is the statistical analysis appropriate to answer the research question?", prompt_pt="A análise estatística é apropriada para responder à questão de pesquisa?", options=_MMAT_OPTIONS),
                    ],
                ),
            ],
        ),
        RobCategoryDef(
            key="mixed_methods",
            label="5. Mixed Methods",
            label_pt="5. Métodos Mistos",
            domains=[
                _MMAT_SCREENING_DOMAIN,
                RobDomainDef(
                    id="CAT5",
                    title="Category 5: Mixed Methods Studies",
                    title_pt="Categoria 5: Estudos de Métodos Mistos",
                    questions=[
                        RobQuestionDef(id="5.1", domain_id="CAT5", prompt="Is there an adequate rationale for using a mixed methods design to address the research question?", prompt_pt="Há justificativa adequada para o uso de métodos mistos para a questão de pesquisa?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="5.2", domain_id="CAT5", prompt="Are the different components of the study effectively integrated to answer the research question?", prompt_pt="Os diferentes componentes do estudo são efetivamente integrados para responder à questão?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="5.3", domain_id="CAT5", prompt="Are the outputs of the integration of qualitative and quantitative components adequately interpreted?", prompt_pt="Os resultados da integração dos componentes qualitativo e quantitativo são adequadamente interpretados?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="5.4", domain_id="CAT5", prompt="Are divergences and inconsistencies between quantitative and qualitative results adequately addressed?", prompt_pt="Divergências e inconsistências entre resultados quantitativos e qualitativos são adequadamente abordadas?", options=_MMAT_OPTIONS),
                        RobQuestionDef(id="5.5", domain_id="CAT5", prompt="Do the different components of the study adhere to the quality criteria of each tradition of the methods involved?", prompt_pt="Os diferentes componentes aderem aos critérios de qualidade de cada tradição metodológica envolvida?", options=_MMAT_OPTIONS),
                    ],
                ),
            ],
        ),
    ],
)

NOS_COHORT_SPEC = RobInstrumentSpec(
    id="nos_cohort_v2014",
    instrument_key="nos_cohort",
    name="Newcastle-Ottawa Scale (NOS) — Cohort Studies",
    version="2014",
    reference_citation=(
        "Wells GA, Shea B, O'Connell D, et al. The Newcastle-Ottawa Scale (NOS) for assessing "
        "the quality of nonrandomised studies in meta-analyses. Ottawa Hospital Research Institute."
    ),
    license_note="Openly available for academic systematic reviews with attribution (OHRI).",
    adopted_at="2026-12-06",
    algorithm_disclaimer=_ALGORITHM_DISCLAIMER_EN,
    algorithm_disclaimer_pt=_ALGORITHM_DISCLAIMER_PT,
    requires_outcome=False,
    requires_study_category=False,
    overall_options=["Good quality (7-9 stars)", "Fair quality (5-6 stars)", "Poor quality (0-4 stars)"],
    domains=[
        RobDomainDef(
            id="SEL",
            title="Selection (max 4 stars)",
            title_pt="Seleção (máx. 4 estrelas)",
            max_stars=4.0,
            questions=[
                RobQuestionDef(id="S1", domain_id="SEL", prompt="Representativeness of the exposed cohort", prompt_pt="Representatividade da coorte exposta", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="S2", domain_id="SEL", prompt="Selection of the non-exposed cohort", prompt_pt="Seleção da coorte não exposta", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="S3", domain_id="SEL", prompt="Ascertainment of exposure", prompt_pt="Verificação da exposição", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="S4", domain_id="SEL", prompt="Demonstration that outcome of interest was not present at start of study", prompt_pt="Demonstração de que o desfecho de interesse não estava presente no início do estudo", options=_NOS_BINARY_OPTIONS),
            ],
        ),
        RobDomainDef(
            id="COMP",
            title="Comparability (max 2 stars)",
            title_pt="Comparabilidade (máx. 2 estrelas)",
            max_stars=2.0,
            questions=[
                RobQuestionDef(id="C1", domain_id="COMP", prompt="Comparability of cohorts on the basis of the design or analysis", prompt_pt="Comparabilidade das coortes com base no desenho ou análise", options=_NOS_COMPARABILITY_OPTIONS),
            ],
        ),
        RobDomainDef(
            id="OUT",
            title="Outcome (max 3 stars)",
            title_pt="Desfecho (máx. 3 estrelas)",
            max_stars=3.0,
            questions=[
                RobQuestionDef(id="O1", domain_id="OUT", prompt="Assessment of outcome", prompt_pt="Avaliação do desfecho", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="O2", domain_id="OUT", prompt="Was follow-up long enough for outcomes to occur?", prompt_pt="O seguimento foi longo o suficiente para a ocorrência dos desfechos?", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="O3", domain_id="OUT", prompt="Adequacy of follow-up of cohorts", prompt_pt="Adequação do seguimento das coortes", options=_NOS_BINARY_OPTIONS),
            ],
        ),
    ],
)

NOS_CASE_CONTROL_SPEC = RobInstrumentSpec(
    id="nos_case_control_v2014",
    instrument_key="nos_case_control",
    name="Newcastle-Ottawa Scale (NOS) — Case-Control Studies",
    version="2014",
    reference_citation=(
        "Wells GA, Shea B, O'Connell D, et al. The Newcastle-Ottawa Scale (NOS) for assessing "
        "the quality of nonrandomised studies in meta-analyses. Ottawa Hospital Research Institute."
    ),
    license_note="Openly available for academic systematic reviews with attribution (OHRI).",
    adopted_at="2026-12-06",
    algorithm_disclaimer=_ALGORITHM_DISCLAIMER_EN,
    algorithm_disclaimer_pt=_ALGORITHM_DISCLAIMER_PT,
    requires_outcome=False,
    requires_study_category=False,
    overall_options=["Good quality (7-9 stars)", "Fair quality (5-6 stars)", "Poor quality (0-4 stars)"],
    domains=[
        RobDomainDef(
            id="SEL",
            title="Selection (max 4 stars)",
            title_pt="Seleção (máx. 4 estrelas)",
            max_stars=4.0,
            questions=[
                RobQuestionDef(id="S1", domain_id="SEL", prompt="Is the case definition adequate?", prompt_pt="A definição de caso é adequada?", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="S2", domain_id="SEL", prompt="Representativeness of the cases", prompt_pt="Representatividade dos casos", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="S3", domain_id="SEL", prompt="Selection of controls", prompt_pt="Seleção dos controles", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="S4", domain_id="SEL", prompt="Definition of controls", prompt_pt="Definição dos controles", options=_NOS_BINARY_OPTIONS),
            ],
        ),
        RobDomainDef(
            id="COMP",
            title="Comparability (max 2 stars)",
            title_pt="Comparabilidade (máx. 2 estrelas)",
            max_stars=2.0,
            questions=[
                RobQuestionDef(id="C1", domain_id="COMP", prompt="Comparability of cases and controls on the basis of the design or analysis", prompt_pt="Comparabilidade entre casos e controles com base no desenho ou análise", options=_NOS_COMPARABILITY_OPTIONS),
            ],
        ),
        RobDomainDef(
            id="EXP",
            title="Exposure (max 3 stars)",
            title_pt="Exposição (máx. 3 estrelas)",
            max_stars=3.0,
            questions=[
                RobQuestionDef(id="E1", domain_id="EXP", prompt="Ascertainment of exposure", prompt_pt="Verificação da exposição", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="E2", domain_id="EXP", prompt="Same method of ascertainment for cases and controls", prompt_pt="Mesmo método de verificação para casos e controles", options=_NOS_BINARY_OPTIONS),
                RobQuestionDef(id="E3", domain_id="EXP", prompt="Non-response rate", prompt_pt="Taxa de não resposta", options=_NOS_BINARY_OPTIONS),
            ],
        ),
    ],
)

ROB_INSTRUMENTS: dict[RobInstrumentKey, RobInstrumentSpec] = {
    "rob2": ROB2_SPEC,
    "mmat": MMAT_SPEC,
    "nos_cohort": NOS_COHORT_SPEC,
    "nos_case_control": NOS_CASE_CONTROL_SPEC,
}


def list_rob_instruments() -> list[RobInstrumentSpec]:
    """Return all supported Risk of Bias instruments with versioning and licensing metadata."""
    return [ROB2_SPEC, MMAT_SPEC, NOS_COHORT_SPEC, NOS_CASE_CONTROL_SPEC]


def ensure_rob_instrument_versions_seeded(conn: sqlite3.Connection) -> None:
    """Idempotently seed all RoB instrument version metadata into `rob_instrument_versions`."""
    for spec in ROB_INSTRUMENTS.values():
        conn.execute(
            """
            INSERT INTO rob_instrument_versions (
                id, instrument_key, name, version, reference_citation,
                license_note, adopted_at, schema_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                version = excluded.version,
                reference_citation = excluded.reference_citation,
                license_note = excluded.license_note,
                schema_json = excluded.schema_json
            """,
            (
                spec.id,
                spec.instrument_key,
                spec.name,
                spec.version,
                spec.reference_citation,
                spec.license_note,
                spec.adopted_at,
                spec.model_dump_json(),
            ),
        )


# ---------------------------------------------------------------------------
# Algorithmic Suggestion Engines
# ---------------------------------------------------------------------------

def _is_yes(val: str) -> bool:
    return val in {"Y", "PY"}


def _is_no(val: str) -> bool:
    return val in {"N", "PN"}


def _rob2_d1_judgment(ans: dict[str, str]) -> str | None:
    q11, q12, q13 = ans.get("1.1", ""), ans.get("1.2", ""), ans.get("1.3", "")
    if not (q11 and q12 and q13):
        return None
    if _is_no(q12):
        return "High risk"
    if q12 == "NI" and _is_yes(q13):
        return "High risk"
    if _is_yes(q12) and _is_yes(q11) and ( _is_no(q13) or q13 == "NI" ):
        return "Low risk"
    return "Some concerns"


def _rob2_d2_judgment(ans: dict[str, str]) -> str | None:
    q21, q22, q26 = ans.get("2.1", ""), ans.get("2.2", ""), ans.get("2.6", "")
    if not (q21 and q22 and q26):
        return None
    # Part 1: deviations from intended intervention
    if _is_no(q21) and _is_no(q22):
        part1 = "Low risk"
    else:
        q23 = ans.get("2.3", "")
        if not q23:
            return None
        if _is_no(q23):
            part1 = "Low risk"
        elif q23 == "NI":
            part1 = "Some concerns"
        else:  # 2.3 is Y/PY
            q24 = ans.get("2.4", "")
            if not q24:
                return None
            if _is_no(q24):
                part1 = "Some concerns"
            else:  # 2.4 is Y/PY/NI
                q25 = ans.get("2.5", "")
                if not q25:
                    return None
                part1 = "Some concerns" if _is_yes(q25) else "High risk"

    # Part 2: appropriate analysis (ITT/mITT)
    if _is_yes(q26):
        part2 = "Low risk"
    else:
        q27 = ans.get("2.7", "")
        if not q27:
            return None
        part2 = "Some concerns" if _is_no(q27) else "High risk"

    order = {"Low risk": 0, "Some concerns": 1, "High risk": 2}
    return part1 if order[part1] >= order[part2] else part2


def _rob2_d3_judgment(ans: dict[str, str]) -> str | None:
    q31 = ans.get("3.1", "")
    if not q31:
        return None
    if _is_yes(q31):
        return "Low risk"
    q32 = ans.get("3.2", "")
    if not q32:
        return None
    if _is_yes(q32):
        return "Low risk"
    q33 = ans.get("3.3", "")
    if not q33:
        return None
    if _is_no(q33):
        return "Low risk"
    q34 = ans.get("3.4", "")
    if not q34:
        return None
    return "Some concerns" if _is_no(q34) else "High risk"


def _rob2_d4_judgment(ans: dict[str, str]) -> str | None:
    q41, q42 = ans.get("4.1", ""), ans.get("4.2", "")
    if not (q41 and q42):
        return None
    if _is_yes(q41) or _is_yes(q42):
        return "High risk"
    q43 = ans.get("4.3", "")
    if not q43:
        return None
    if _is_no(q43):
        return "Low risk"
    q44 = ans.get("4.4", "")
    if not q44:
        return None
    if _is_no(q44):
        return "Low risk"
    q45 = ans.get("4.5", "")
    if not q45:
        return None
    return "Some concerns" if _is_no(q45) else "High risk"


def _rob2_d5_judgment(ans: dict[str, str]) -> str | None:
    q51, q52, q53 = ans.get("5.1", ""), ans.get("5.2", ""), ans.get("5.3", "")
    if not (q51 and q52 and q53):
        return None
    if _is_yes(q52) or _is_yes(q53):
        return "High risk"
    if _is_yes(q51) and _is_no(q52) and _is_no(q53):
        return "Low risk"
    return "Some concerns"


def evaluate_rob2_suggestions(
    responses: list[RobResponseInput],
) -> tuple[dict[str, str], str | None]:
    """Compute RoB 2 per-domain and overall suggested judgments from signaling questions."""
    ans = {r.question_id: r.response_value.strip() for r in responses if r.response_value.strip()}
    domain_map: dict[str, str] = {}
    evaluators = {
        "D1": _rob2_d1_judgment,
        "D2": _rob2_d2_judgment,
        "D3": _rob2_d3_judgment,
        "D4": _rob2_d4_judgment,
        "D5": _rob2_d5_judgment,
    }
    for dom_id, fn in evaluators.items():
        res = fn(ans)
        if res is not None:
            domain_map[dom_id] = res

    overall: str | None = None
    if len(domain_map) == 5:
        vals = list(domain_map.values())
        if any(v == "High risk" for v in vals):
            overall = "High risk"
        elif any(v == "Some concerns" for v in vals):
            overall = "Some concerns"
        else:
            overall = "Low risk"
    return domain_map, overall


def _required_rob2_questions(ans: dict[str, str]) -> list[str]:
    req = ["1.1", "1.2", "1.3", "2.1", "2.2", "2.6", "3.1", "4.1", "4.2", "4.3", "5.1", "5.2", "5.3"]
    if ans.get("2.1") in {"Y", "PY", "NI"} or ans.get("2.2") in {"Y", "PY", "NI"}:
        req.append("2.3")
    if ans.get("2.3") in {"Y", "PY"}:
        req.append("2.4")
    if ans.get("2.4") in {"Y", "PY", "NI"}:
        req.append("2.5")
    if ans.get("2.6") in {"N", "PN", "NI"}:
        req.append("2.7")
    if ans.get("3.1") in {"N", "PN", "NI"}:
        req.append("3.2")
    if ans.get("3.2") in {"N", "PN"}:
        req.append("3.3")
    if ans.get("3.3") in {"Y", "PY", "NI"}:
        req.append("3.4")
    if ans.get("4.3") in {"Y", "PY", "NI"}:
        req.append("4.4")
    if ans.get("4.4") in {"Y", "PY", "NI"}:
        req.append("4.5")
    return req


def _compute_suggestions_and_validate(
    req: RobSubmitRequest,
) -> tuple[dict[str, str], str | None, float | None, float | None]:
    """Validate instrument rules (especially on mark_complete=True) and compute suggestions/scores."""
    spec = ROB_INSTRUMENTS[req.instrument_key]
    ans = {r.question_id: r.response_value.strip() for r in req.responses if r.response_value.strip()}

    if req.instrument_key == "rob2":
        if req.mark_complete and not req.outcome_label.strip():
            raise ValueError("RoB 2 requires an explicit outcome label before marking Complete.")
        for r in req.responses:
            if r.response_value and r.response_value not in {"Y", "PY", "PN", "N", "NI", "NA"}:
                raise ValueError(f"Invalid RoB 2 response '{r.response_value}' for {r.question_id}.")
        if req.mark_complete:
            missing = [qid for qid in _required_rob2_questions(ans) if not ans.get(qid)]
            if missing:
                raise ValueError(f"Missing required RoB 2 signaling questions: {', '.join(missing)}")
        dom_sug, overall_sug = evaluate_rob2_suggestions(req.responses)
        return dom_sug, overall_sug, None, None

    if req.instrument_key == "mmat":
        cat_map = {c.key: c for c in spec.categories}
        if req.study_category and req.study_category not in cat_map:
            raise ValueError(f"Invalid MMAT study category '{req.study_category}'.")
        if req.mark_complete and not req.study_category:
            raise ValueError("MMAT requires selecting a study_category before marking Complete.")
        for r in req.responses:
            if r.response_value and r.response_value not in {"Yes", "No", "Can't tell"}:
                raise ValueError(f"Invalid MMAT response '{r.response_value}' for {r.question_id}.")

        dom_sug: dict[str, str] = {}
        score_total: float | None = None
        score_max: float | None = 5.0
        overall_sug: str | None = None

        if req.study_category:
            cat = cat_map[req.study_category]
            required_qids: list[str] = []
            cat_yes = 0
            cat_answered = 0
            for d in cat.domains:
                for q in d.questions:
                    required_qids.append(q.id)
                    val = ans.get(q.id, "")
                    if d.id != "SCREEN" and val:
                        cat_answered += 1
                        if val == "Yes":
                            cat_yes += 1
            if req.mark_complete:
                missing = [qid for qid in required_qids if not ans.get(qid)]
                if missing:
                    raise ValueError(f"Missing required MMAT criteria: {', '.join(missing)}")
            s1, s2 = ans.get("S1", ""), ans.get("S2", "")
            if s1 == "No" or s2 == "No":
                dom_sug["SCREEN"] = "Screening failed"
                overall_sug = "Screening failed"
            elif s1 == "Yes" and s2 == "Yes":
                dom_sug["SCREEN"] = "Screening passed"
            if cat_answered > 0:
                score_total = float(cat_yes)
                if overall_sug is None and cat_answered == 5:
                    if cat_yes == 5:
                        overall_sug = "High methodological quality (5/5)"
                    elif cat_yes == 4:
                        overall_sug = "Moderate-high quality (4/5)"
                    elif cat_yes == 3:
                        overall_sug = "Moderate quality (3/5)"
                    else:
                        overall_sug = "Low methodological quality (<3/5)"
        return dom_sug, overall_sug, score_total, score_max

    # NOS (Cohort or Case-Control)
    valid_q_options: dict[str, dict[str, float]] = {}
    all_qids: list[str] = []
    domain_questions: dict[str, list[RobQuestionDef]] = {}
    for d in spec.domains:
        domain_questions[d.id] = d.questions
        for q in d.questions:
            all_qids.append(q.id)
            valid_q_options[q.id] = {o.value: float(o.score or 0.0) for o in q.options}

    for r in req.responses:
        if r.response_value:
            opts = valid_q_options.get(r.question_id)
            if opts is None:
                raise ValueError(f"Unknown NOS question '{r.question_id}' for {req.instrument_key}.")
            if r.response_value not in opts:
                raise ValueError(f"Invalid NOS response '{r.response_value}' for {r.question_id}.")

    if req.mark_complete:
        missing = [qid for qid in all_qids if not ans.get(qid)]
        if missing:
            raise ValueError(f"Missing required NOS items: {', '.join(missing)}")

    dom_sug = {}
    total_stars = 0.0
    answered_any = False
    for d in spec.domains:
        d_stars = 0.0
        d_answered = 0
        for q in d.questions:
            val = ans.get(q.id, "")
            if val:
                answered_any = True
                d_answered += 1
                d_stars += valid_q_options[q.id][val]
        total_stars += d_stars
        if d_answered > 0:
            dom_sug[d.id] = f"{int(d_stars)}/{int(d.max_stars or 0)} stars"

    overall_sug = None
    if answered_any and len(ans) == len(all_qids):
        if total_stars >= 7:
            overall_sug = "Good quality (7-9 stars)"
        elif total_stars >= 5:
            overall_sug = "Fair quality (5-6 stars)"
        else:
            overall_sug = "Poor quality (0-4 stars)"

    return dom_sug, overall_sug, (total_stars if answered_any else None), 9.0


# ---------------------------------------------------------------------------
# Persistence & Query Operations
# ---------------------------------------------------------------------------

def _hydrate_assessment(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
) -> RobAssessmentRecord:
    resp_rows = conn.execute(
        """
        SELECT * FROM rob_responses
        WHERE assessment_id = ?
        ORDER BY domain_id ASC, question_id ASC
        """,
        (row["id"],),
    ).fetchall()
    responses = [
        RobResponseRecord(
            id=r["id"],
            assessment_id=r["assessment_id"],
            domain_id=r["domain_id"],
            question_id=r["question_id"],
            response_value=r["response_value"],
            justification=r["justification"] or "",
            evidence_quote=r["evidence_quote"] or "",
            evidence_page=r["evidence_page"],
            updated_at=r["updated_at"],
        )
        for r in resp_rows
    ]
    raw_dom = json_loads(row["domain_judgments_json"], {}) or {}
    domain_judgments: dict[str, RobDomainJudgment] = {}
    for dom_id, payload in raw_dom.items():
        if isinstance(payload, dict):
            domain_judgments[dom_id] = RobDomainJudgment(
                domain_id=dom_id,
                suggested_judgment=payload.get("suggested_judgment"),
                final_judgment=payload.get("final_judgment"),
                justification=str(payload.get("justification") or ""),
                evidence_quote=str(payload.get("evidence_quote") or ""),
                evidence_page=payload.get("evidence_page"),
            )

    keys = row.keys()
    return RobAssessmentRecord(
        id=row["id"],
        review_id=row["review_id"],
        article_id=row["article_id"],
        assessor_id=row["assessor_id"],
        assessor_username=row["assessor_username"] if "assessor_username" in keys else None,
        assessor_display_name=row["assessor_display_name"] if "assessor_display_name" in keys else None,
        instrument_key=row["instrument_key"],
        instrument_version_id=row["instrument_version_id"],
        outcome_label=row["outcome_label"] or "",
        study_category=row["study_category"],
        status=row["status"],
        is_consensus=bool(row["is_consensus"]),
        suggested_overall_judgment=row["suggested_overall_judgment"],
        final_overall_judgment=row["final_overall_judgment"],
        domain_judgments=domain_judgments,
        score_total=row["score_total"],
        score_max=row["score_max"],
        notes=row["notes"] or "",
        responses=responses,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
    )


def save_rob_assessment(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    article_id: str,
    assessor_id: str,
    req: RobSubmitRequest,
    is_consensus: bool = False,
) -> RobAssessmentRecord:
    """Save or update an individual or manual consensus RoB assessment."""
    ensure_rob_instrument_versions_seeded(conn)
    spec = ROB_INSTRUMENTS[req.instrument_key]
    outcome_clean = " ".join(req.outcome_label.split()) if spec.requires_outcome else ""

    dom_suggestions, overall_suggestion, score_total, score_max = _compute_suggestions_and_validate(req)

    # Merge algorithmic domain suggestions with researcher-provided final judgments & notes
    merged_domains: dict[str, dict[str, Any]] = {}
    all_dom_ids = set(dom_suggestions.keys()) | set(req.domain_judgments.keys())
    for dom_id in sorted(all_dom_ids):
        existing_dj = req.domain_judgments.get(dom_id)
        merged_domains[dom_id] = {
            "domain_id": dom_id,
            "suggested_judgment": dom_suggestions.get(dom_id),
            "final_judgment": existing_dj.final_judgment if existing_dj else None,
            "justification": existing_dj.justification if existing_dj else "",
            "evidence_quote": existing_dj.evidence_quote if existing_dj else "",
            "evidence_page": existing_dj.evidence_page if existing_dj else None,
        }

    status: RobAssessmentStatus = "complete" if req.mark_complete else "in_progress"
    now = utc_now_iso()
    completed_at = now if status == "complete" else None
    is_cons_int = 1 if is_consensus else 0

    existing = conn.execute(
        """
        SELECT id FROM rob_assessments
        WHERE review_id = ? AND article_id = ? AND instrument_key = ?
          AND outcome_label = ? AND assessor_id = ? AND is_consensus = ?
        """,
        (review_id, article_id, req.instrument_key, outcome_clean, assessor_id, is_cons_int),
    ).fetchone()

    if existing is not None:
        assessment_id = str(existing["id"])
        conn.execute(
            """
            UPDATE rob_assessments
            SET instrument_version_id = ?,
                study_category = ?,
                status = ?,
                suggested_overall_judgment = ?,
                final_overall_judgment = ?,
                domain_judgments_json = ?,
                score_total = ?,
                score_max = ?,
                notes = ?,
                updated_at = ?,
                completed_at = ?
            WHERE id = ?
            """,
            (
                spec.id,
                req.study_category,
                status,
                overall_suggestion,
                req.final_overall_judgment,
                json_dumps(merged_domains),
                score_total,
                score_max,
                req.notes.strip(),
                now,
                completed_at,
                assessment_id,
            ),
        )
    else:
        assessment_id = new_id()
        conn.execute(
            """
            INSERT INTO rob_assessments (
                id, review_id, article_id, assessor_id, instrument_key,
                instrument_version_id, outcome_label, study_category, status,
                is_consensus, suggested_overall_judgment, final_overall_judgment,
                domain_judgments_json, score_total, score_max, notes,
                created_at, updated_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assessment_id,
                review_id,
                article_id,
                assessor_id,
                req.instrument_key,
                spec.id,
                outcome_clean,
                req.study_category,
                status,
                is_cons_int,
                overall_suggestion,
                req.final_overall_judgment,
                json_dumps(merged_domains),
                score_total,
                score_max,
                req.notes.strip(),
                now,
                now,
                completed_at,
            ),
        )

    # Upsert question-level responses
    for resp in req.responses:
        val_clean = resp.response_value.strip()
        if not val_clean and not resp.justification.strip() and not resp.evidence_quote.strip():
            conn.execute(
                "DELETE FROM rob_responses WHERE assessment_id = ? AND question_id = ?",
                (assessment_id, resp.question_id),
            )
            continue
        conn.execute(
            """
            INSERT INTO rob_responses (
                id, assessment_id, domain_id, question_id, response_value,
                justification, evidence_quote, evidence_page, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(assessment_id, question_id) DO UPDATE SET
                domain_id = excluded.domain_id,
                response_value = excluded.response_value,
                justification = excluded.justification,
                evidence_quote = excluded.evidence_quote,
                evidence_page = excluded.evidence_page,
                updated_at = excluded.updated_at
            """,
            (
                new_id(),
                assessment_id,
                resp.domain_id,
                resp.question_id,
                val_clean,
                resp.justification.strip(),
                resp.evidence_quote.strip(),
                resp.evidence_page,
                now,
            ),
        )

    saved_row = conn.execute(
        """
        SELECT ra.*, u.username AS assessor_username, u.display_name AS assessor_display_name
        FROM rob_assessments ra
        JOIN users u ON u.id = ra.assessor_id
        WHERE ra.id = ?
        """,
        (assessment_id,),
    ).fetchone()
    assert saved_row is not None
    return _hydrate_assessment(conn, saved_row)


def _compute_unmatched_answers(
    assessments: list[RobAssessmentRecord],
) -> list[RobUnmatchedAnswer]:
    """Detect differences across individual assessors by question, domain judgment, and overall judgment."""
    if len(assessments) < 2:
        return []
    unmatched: list[RobUnmatchedAnswer] = []

    # 1. Question-level differences
    q_map: dict[tuple[str, str], dict[str, str]] = {}
    for a in assessments:
        who = a.assessor_username or a.assessor_id
        for r in a.responses:
            if r.response_value:
                q_map.setdefault((r.domain_id, r.question_id), {})[who] = r.response_value
    for (dom_id, qid), vals in sorted(q_map.items()):
        if len(vals) >= 2 and len(set(vals.values())) > 1:
            unmatched.append(
                RobUnmatchedAnswer(
                    domain_id=dom_id,
                    question_id=qid,
                    kind="question",
                    assessor_values=vals,
                )
            )

    # 2. Domain-judgment differences (comparing effective judgment: final_judgment or suggested_judgment)
    d_map: dict[str, dict[str, str]] = {}
    for a in assessments:
        who = a.assessor_username or a.assessor_id
        for dom_id, dj in a.domain_judgments.items():
            eff = dj.final_judgment or dj.suggested_judgment
            if eff:
                d_map.setdefault(dom_id, {})[who] = eff
    for dom_id, vals in sorted(d_map.items()):
        if len(vals) >= 2 and len(set(vals.values())) > 1:
            unmatched.append(
                RobUnmatchedAnswer(
                    domain_id=dom_id,
                    question_id=None,
                    kind="domain_judgment",
                    assessor_values=vals,
                )
            )

    # 3. Overall judgment differences
    overall_vals: dict[str, str] = {}
    for a in assessments:
        who = a.assessor_username or a.assessor_id
        eff = a.final_overall_judgment or a.suggested_overall_judgment
        if eff:
            overall_vals[who] = eff
    if len(overall_vals) >= 2 and len(set(overall_vals.values())) > 1:
        unmatched.append(
            RobUnmatchedAnswer(
                domain_id="OVERALL",
                question_id=None,
                kind="overall_judgment",
                assessor_values=overall_vals,
            )
        )
    return unmatched


def get_article_rob_view(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    article_id: str,
    instrument_key: RobInstrumentKey,
    outcome_label: str,
    requester_id: str,
    blind_mode: bool,
) -> ArticleRobView:
    """Return RoB assessments for an article/instrument/outcome, strictly enforcing Blind Mode."""
    spec = ROB_INSTRUMENTS[instrument_key]
    outcome_clean = " ".join(outcome_label.split()) if spec.requires_outcome else ""

    rows = conn.execute(
        """
        SELECT ra.*, u.username AS assessor_username, u.display_name AS assessor_display_name
        FROM rob_assessments ra
        JOIN users u ON u.id = ra.assessor_id
        WHERE ra.review_id = ? AND ra.article_id = ? AND ra.instrument_key = ?
          AND ra.outcome_label = ?
        ORDER BY ra.is_consensus DESC, ra.updated_at DESC
        """,
        (review_id, article_id, instrument_key, outcome_clean),
    ).fetchall()

    # Existing outcome labels for this article & instrument (own only if blind mode)
    if blind_mode:
        outcome_rows = conn.execute(
            """
            SELECT DISTINCT outcome_label FROM rob_assessments
            WHERE review_id = ? AND article_id = ? AND instrument_key = ?
              AND assessor_id = ? AND is_consensus = 0 AND outcome_label != ''
            ORDER BY outcome_label ASC
            """,
            (review_id, article_id, instrument_key, requester_id),
        ).fetchall()
    else:
        outcome_rows = conn.execute(
            """
            SELECT DISTINCT outcome_label FROM rob_assessments
            WHERE review_id = ? AND article_id = ? AND instrument_key = ?
              AND outcome_label != ''
            ORDER BY outcome_label ASC
            """,
            (review_id, article_id, instrument_key),
        ).fetchall()
    existing_outcomes = [str(r["outcome_label"]) for r in outcome_rows]

    my_assessment: RobAssessmentRecord | None = None
    peer_assessments: list[RobAssessmentRecord] = []
    consensus_assessment: RobAssessmentRecord | None = None

    for r in rows:
        is_cons = bool(r["is_consensus"])
        if is_cons:
            if not blind_mode:
                consensus_assessment = _hydrate_assessment(conn, r)
            continue
        if r["assessor_id"] == requester_id:
            my_assessment = _hydrate_assessment(conn, r)
        elif not blind_mode:
            peer_assessments.append(_hydrate_assessment(conn, r))

    unmatched: list[RobUnmatchedAnswer] = []
    if not blind_mode:
        all_individual = ([my_assessment] if my_assessment else []) + peer_assessments
        unmatched = _compute_unmatched_answers(all_individual)

    return ArticleRobView(
        review_id=review_id,
        article_id=article_id,
        instrument_key=instrument_key,
        outcome_label=outcome_clean,
        blind_mode_active=blind_mode,
        my_assessment=my_assessment,
        peer_assessments=peer_assessments,
        consensus_assessment=consensus_assessment,
        unmatched_answers=unmatched,
        existing_outcomes=existing_outcomes,
    )


def list_review_rob_summary(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    requester_id: str,
    blind_mode: bool,
    instrument_key: RobInstrumentKey | None = None,
) -> list[RobSummaryItem]:
    """List RoB assessment summaries for articles in the review (Blind Mode compliant)."""
    params: list[Any] = [review_id]
    inst_filter = ""
    if instrument_key is not None:
        inst_filter = "AND ra.instrument_key = ?"
        params.append(instrument_key)

    rows = conn.execute(
        f"""
        SELECT ra.*, a.title AS article_title,
               u.username AS assessor_username, u.display_name AS assessor_display_name
        FROM rob_assessments ra
        JOIN articles a ON a.id = ra.article_id
        JOIN users u ON u.id = ra.assessor_id
        WHERE ra.review_id = ? AND a.record_status = 'active' {inst_filter}
        ORDER BY a.title ASC, ra.outcome_label ASC
        """,
        tuple(params),
    ).fetchall()

    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in rows:
        is_cons = bool(r["is_consensus"])
        if blind_mode and (is_cons or r["assessor_id"] != requester_id):
            continue
        key = (str(r["article_id"]), str(r["instrument_key"]), str(r["outcome_label"] or ""))
        bucket = grouped.setdefault(
            key,
            {
                "article_id": str(r["article_id"]),
                "title": str(r["article_title"]),
                "instrument_key": r["instrument_key"],
                "outcome_label": str(r["outcome_label"] or ""),
                "mine": None,
                "peers": [],
                "consensus": None,
            },
        )
        rec = _hydrate_assessment(conn, r)
        if is_cons:
            bucket["consensus"] = rec
        elif r["assessor_id"] == requester_id:
            bucket["mine"] = rec
        else:
            bucket["peers"].append(rec)

    items: list[RobSummaryItem] = []
    for bucket in grouped.values():
        mine: RobAssessmentRecord | None = bucket["mine"]
        peers: list[RobAssessmentRecord] = bucket["peers"]
        cons: RobAssessmentRecord | None = bucket["consensus"]
        unmatched = (
            _compute_unmatched_answers(([mine] if mine else []) + peers)
            if not blind_mode
            else []
        )
        items.append(
            RobSummaryItem(
                article_id=bucket["article_id"],
                title=bucket["title"],
                outcome_label=bucket["outcome_label"],
                instrument_key=bucket["instrument_key"],
                my_status=mine.status if mine else "not_started",
                my_suggested_judgment=mine.suggested_overall_judgment if mine else None,
                my_final_judgment=(mine.final_overall_judgment or mine.suggested_overall_judgment) if mine else None,
                consensus_status=cons.status if cons else None,
                consensus_judgment=(cons.final_overall_judgment or cons.suggested_overall_judgment) if cons else None,
                has_unmatched_answers=len(unmatched) > 0,
                peer_count=len(peers) if not blind_mode else 0,
            )
        )
    return items


def export_rob_assessments(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    requester_id: str,
    blind_mode: bool,
    fmt: str = "csv",
    instrument_key: RobInstrumentKey | None = None,
    consensus_only: bool = False,
) -> RobExportResult:
    """Export RoB assessments (with instrument version, assessor, judgments, justifications, evidence)."""
    if fmt not in {"csv", "json"}:
        raise ValueError("Unsupported RoB export format. Use 'csv' or 'json'.")

    ensure_rob_instrument_versions_seeded(conn)
    params: list[Any] = [review_id]
    filters: list[str] = ["ra.review_id = ?", "a.record_status = 'active'"]
    if instrument_key is not None:
        filters.append("ra.instrument_key = ?")
        params.append(instrument_key)
    if blind_mode:
        # Strict Blind Mode: export ONLY the requester's own individual assessments
        filters.append("ra.assessor_id = ? AND ra.is_consensus = 0")
        params.append(requester_id)
    elif consensus_only:
        filters.append("ra.is_consensus = 1")

    where_sql = " AND ".join(filters)
    rows = conn.execute(
        f"""
        SELECT ra.*, a.title AS article_title,
               u.username AS assessor_username,
               riv.name AS instrument_name,
               riv.version AS instrument_version,
               riv.reference_citation AS instrument_reference,
               riv.license_note AS instrument_license
        FROM rob_assessments ra
        JOIN articles a ON a.id = ra.article_id
        JOIN users u ON u.id = ra.assessor_id
        JOIN rob_instrument_versions riv ON riv.id = ra.instrument_version_id
        WHERE {where_sql}
        ORDER BY a.title ASC, ra.instrument_key ASC, ra.outcome_label ASC, ra.is_consensus DESC
        """,
        tuple(params),
    ).fetchall()

    records_payload: list[dict[str, Any]] = []
    flat_rows: list[list[Any]] = []
    for r in rows:
        rec = _hydrate_assessment(conn, r)
        record_dict = {
            "review_id": review_id,
            "article_id": rec.article_id,
            "article_title": r["article_title"],
            "instrument_key": rec.instrument_key,
            "instrument_name": r["instrument_name"],
            "instrument_version": r["instrument_version"],
            "instrument_reference": r["instrument_reference"],
            "instrument_license": r["instrument_license"],
            "outcome_label": rec.outcome_label,
            "study_category": rec.study_category,
            "assessor_id": rec.assessor_id,
            "assessor_username": r["assessor_username"],
            "is_consensus": rec.is_consensus,
            "status": rec.status,
            "suggested_overall_judgment": rec.suggested_overall_judgment,
            "final_overall_judgment": rec.final_overall_judgment,
            "score_total": rec.score_total,
            "score_max": rec.score_max,
            "domain_judgments": {k: v.model_dump() for k, v in rec.domain_judgments.items()},
            "responses": [resp.model_dump() for resp in rec.responses],
            "notes": rec.notes,
            "completed_at": rec.completed_at,
        }
        records_payload.append(record_dict)

        if rec.responses:
            for resp in rec.responses:
                dj = rec.domain_judgments.get(resp.domain_id)
                flat_rows.append(
                    [
                        review_id,
                        rec.article_id,
                        r["article_title"],
                        rec.instrument_key,
                        r["instrument_name"],
                        r["instrument_version"],
                        rec.outcome_label,
                        rec.study_category or "",
                        r["assessor_username"],
                        "consensus" if rec.is_consensus else "individual",
                        rec.status,
                        resp.domain_id,
                        resp.question_id,
                        resp.response_value,
                        dj.suggested_judgment if dj else "",
                        dj.final_judgment if dj else "",
                        rec.suggested_overall_judgment or "",
                        rec.final_overall_judgment or "",
                        rec.score_total if rec.score_total is not None else "",
                        rec.score_max if rec.score_max is not None else "",
                        resp.justification,
                        resp.evidence_quote,
                        resp.evidence_page if resp.evidence_page is not None else "",
                        rec.completed_at or "",
                    ]
                )
        else:
            flat_rows.append(
                [
                    review_id,
                    rec.article_id,
                    r["article_title"],
                    rec.instrument_key,
                    r["instrument_name"],
                    r["instrument_version"],
                    rec.outcome_label,
                    rec.study_category or "",
                    r["assessor_username"],
                    "consensus" if rec.is_consensus else "individual",
                    rec.status,
                    "",
                    "",
                    "",
                    "",
                    "",
                    rec.suggested_overall_judgment or "",
                    rec.final_overall_judgment or "",
                    rec.score_total if rec.score_total is not None else "",
                    rec.score_max if rec.score_max is not None else "",
                    rec.notes,
                    "",
                    "",
                    rec.completed_at or "",
                ]
            )

    if fmt == "json":
        content = json.dumps(
            {
                "review_id": review_id,
                "blind_mode_active": blind_mode,
                "assessments": records_payload,
            },
            ensure_ascii=False,
            indent=2,
        )
        return RobExportResult(
            format="json",
            filename=f"crivo_rob_{review_id}.json",
            content=content,
            record_count=len(records_payload),
            blind_mode_active=blind_mode,
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "review_id",
            "article_id",
            "article_title",
            "instrument_key",
            "instrument_name",
            "instrument_version",
            "outcome_label",
            "study_category",
            "assessor_username",
            "assessment_role",
            "status",
            "domain_id",
            "question_id",
            "response_value",
            "domain_suggested_judgment",
            "domain_final_judgment",
            "suggested_overall_judgment",
            "final_overall_judgment",
            "score_total",
            "score_max",
            "justification",
            "evidence_quote",
            "evidence_page",
            "completed_at",
        ]
    )
    for row in flat_rows:
        writer.writerow([sanitize_csv_cell(v) for v in row])
    return RobExportResult(
        format="csv",
        filename=f"crivo_rob_{review_id}.csv",
        content=buf.getvalue(),
        record_count=len(records_payload),
        blind_mode_active=blind_mode,
    )
