"""TrackGuard - 동일 객체 추적 기반 이벤트형 침입 관제 (FinalTerm, Edge System)

모듈
  geometry   박스 IoU, 발 위치, point-in-polygon
  tracker    다중 객체 추적기 (직접 구현, track ID)            F1
  events     이벤트 생명주기 ENTER → STAY → EXIT                F1
  config     경비 모드 · ROI · 대상 클래스 · 스케줄             F2
  client     서버 REST 클라이언트 (장치 키 인증, Outbox 재전송)
  sync       원격 설정 동기화 (ETag 폴링)                        F2
  edge       detect.py 에서 쓰는 진입점 TrackGuard
  legacy     공통평가 02 쿨다운 방식 재현 (비교 실험 기준선)
  scenarios  가림 · 교차 등 합성 테스트 시나리오
  evaluate   두 방식 비교 지표 (중복 · 누락 · 오탐 · ID 전환)
"""
