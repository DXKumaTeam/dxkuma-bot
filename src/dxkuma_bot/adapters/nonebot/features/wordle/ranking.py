"""猜歌准确率记分，公式与旧仓 wordle/ranking.py 一致。"""

from __future__ import annotations

from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import WordleScore


class WordleRanking:
    SCORE_BASE = Fraction(101, 100)
    SCORE_BONUS_OC = Fraction(501, 500)
    SCORE_PT_PENALTY = Fraction(991, 1000)
    SCORE_AD_PENALTY = Fraction(993, 1000)
    SCORE_IT_PENALTY = Fraction(199, 200)
    SCORE_NON_GUESSER_PENALTY = Fraction(49, 50)

    @staticmethod
    def _to_fraction(value: float | Fraction | str) -> Fraction:
        return value if isinstance(value, Fraction) else Fraction(str(value))

    def _compute_score(
        self,
        oc_times: int = 1,
        it_times: int = 0,
        pt_times: int = 0,
        ad_times: int = 0,
        is_guesser: bool = False,
    ) -> Fraction:
        score = self.SCORE_BASE
        if oc_times <= 0:
            score *= self.SCORE_BONUS_OC

        if pt_times > 0:
            score *= self.SCORE_PT_PENALTY**pt_times
        elif ad_times > 0:
            score *= self.SCORE_AD_PENALTY**ad_times
        elif it_times > 0:
            score *= self.SCORE_IT_PENALTY**it_times

        if not is_guesser:
            score *= self.SCORE_NON_GUESSER_PENALTY
        return score

    async def add_score(
        self,
        session: AsyncSession,
        owner_id: int,
        oc_times: int,
        it_times: int,
        pt_times: int,
        ad_times: int,
        is_guesser: bool,
    ) -> None:
        score = self._compute_score(
            oc_times, it_times, pt_times, ad_times, is_guesser
        )
        session.add(
            WordleScore(
                owner_id=owner_id,
                oc_times=oc_times,
                it_times=it_times,
                pt_times=pt_times,
                ad_times=ad_times,
                is_guesser=is_guesser,
                score=float(score),
            )
        )
        await session.flush()

    async def avg_scores(
        self, session: AsyncSession
    ) -> list[tuple[int, Fraction, int]]:
        rows = await session.execute(
            select(WordleScore.owner_id, WordleScore.score)
        )
        score_map: dict[int, tuple[Fraction, int]] = {}
        for owner_id, raw_score in rows:
            score = self._to_fraction(raw_score)
            total, count = score_map.get(owner_id, (Fraction(), 0))
            score_map[owner_id] = (total + score, count + 1)

        scores = [
            (owner_id, total / count, count)
            for owner_id, (total, count) in score_map.items()
            if count > 0
        ]
        scores.sort(key=lambda item: item[1], reverse=True)
        return scores

    async def get_score(
        self, session: AsyncSession, owner_id: int
    ) -> tuple[Fraction, int]:
        rows = list(
            await session.scalars(
                select(WordleScore.score).where(
                    WordleScore.owner_id == owner_id
                )
            )
        )
        if not rows:
            return Fraction(), 0
        total = Fraction()
        for row in rows:
            total += self._to_fraction(row)
        return total / len(rows), len(rows)


wordle_ranking = WordleRanking()
