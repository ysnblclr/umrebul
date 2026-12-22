import json

from umrebul import sikayetvar as sv
from umrebul.scoring import reputation_score


def _page(payload: str) -> str:
    # Next.js sayfaları veriyi self.__next_f.push([1,"..."]) parçaları olarak gömer
    return f'<script>self.__next_f.push([1,{json.dumps(payload)}])</script>'


PAYLOAD = (
    '"brand":{"id":1,"name":"Hisar Turizm","logo":"x","complaintCount":51,"rating":"3.6"},'
    '"companyStats":[{"period":"all","resolveRatio":70,"surveyCount":97,"resolvedCount":68,"complaintCount":137,'
    '"starDistribution":[{"point":1,"count":27},{"point":2,"count":2},{"point":4,"count":13},{"point":5,"count":55}]},'
    '{"period":"l1y","resolveRatio":69,"surveyCount":35,"resolvedCount":24,"complaintCount":51,"starDistribution":[]}],"x":1'
)


def test_parse_uses_all_time_stats():
    rep = sv.parse(_page(PAYLOAD), "hisar-turizm", "https://www.sikayetvar.com/hisar-turizm")
    assert rep.brand_name == "Hisar Turizm"
    assert rep.complaints == 137 and rep.complaints_1y == 51
    assert rep.surveys == 97 and rep.rating == 3.7       # yıldız dağılımından: 358 / 97
    assert rep.satisfaction == 70                          # 4-5 yıldız payı


def test_slug_candidates_and_name_match():
    assert sv.slug_candidates("Elçi Tur")[:2] == ["elci-tur", "elci-turizm"]
    assert sv.name_matches("İsra Tur", "İsra Turizm")
    assert not sv.name_matches("Hisar Turizm", "İsra Turizm")


def test_reputation_score_shrinks_small_samples():
    few = {"rating": 1.0, "surveys": 2}
    many = {"rating": 1.0, "surveys": 40}
    assert reputation_score(few) > reputation_score(many)   # 2 değerlendirme puanı fazla oynatmaz
    assert abs(reputation_score({"rating": 5.0, "surveys": 40}) - 1.0) < 1e-9
