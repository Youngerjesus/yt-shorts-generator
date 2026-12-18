# 기술 구성

Python 3.11 이상의 표준 라이브러리로 데이터 형식과 CLI를 구현한다. 설치용 빌드 도구는 setuptools다. Figma 플러그인은 JavaScript와 HTML을 사용하며 빌드 과정이 없다.

`scripts/verify`는 Python unittest와 Node.js 20 이상의 node:test를 실행한다. 데이터베이스나 외부 모델, Figma 계정에 접근하지 않는다.
