"""业务接口闭环测试；输入与文档中的接口示例一致。"""
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.session import get_db
from app.main import app
from app.models import Base
from app.services.bootstrap import ensure_bootstrap_user


@pytest.fixture
def client(monkeypatch):
    """内存库 + 模型替身：测试不访问真实模型，也不读取本地 .env 中的密钥。"""
    from app.services import ad_recommendations, creative_plans, diagnosis, inventory_advice, review
    from app.services.llm import LLMNotConfiguredError

    def unavailable(*args, **kwargs):
        raise LLMNotConfiguredError('测试环境：使用规则回退')

    for module in [diagnosis, creative_plans, review, ad_recommendations, inventory_advice]:
        monkeypatch.setattr(module, 'create_json_chat_completion', unavailable)

    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        ensure_bootstrap_user(db, email='demo@example.com', display_name='演示管理员', password='Course-demo-2026!')

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as browser:
            response = browser.post('/api/v1/auth/login', json={'email': 'demo@example.com', 'password': 'Course-demo-2026!'})
            assert response.status_code == 200, response.text
            browser.headers['Authorization'] = 'Bearer ' + response.json()['access_token']
            yield browser
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def create(client, path, payload):
    response = client.post('/api/v1' + path, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def product(client):
    store = create(client, '/stores', {'name': '示例食品店', 'platform': 'douyin'})
    return create(client, '/products', {'store_id': store['id'], 'name': '低糖燕麦饼干', 'platform': 'douyin', 'price': 29.9, 'cost': 12.5, 'selling_points': ['独立包装', '便于携带']})


def test_inventory_flow_and_failed_outbound(client):
    item = product(client)
    path = f"/products/{item['id']}"
    sku = create(client, path + '/skus', {'sku_code': 'OAT-12', 'name': '12 包装', 'initial_quantity': 100, 'warning_threshold': 20})
    movement_path = path + f"/skus/{sku['id']}/inventory-movements"
    moved = create(client, movement_path, {'movement_type': 'outbound', 'quantity_delta': -10, 'reason': '手工出库'})
    assert moved['after_quantity'] == 90
    assert client.post('/api/v1' + movement_path, json={'movement_type': 'outbound', 'quantity_delta': -1000}).status_code == 400
    detail = client.get('/api/v1' + path).json()
    assert detail['skus'][0]['inventory_item']['quantity'] == 90
    assert client.get(f"/api/v1/stores/{item['store_id']}/inventory-summary").status_code == 200


def test_competitor_creative_performance_review_flow(client):
    item = product(client)
    path = f"/products/{item['id']}"
    create(client, path + '/competitors', {'name': '同类早餐饼干', 'platform': 'douyin', 'price': 25.9, 'selling_points': ['大包装']})
    create(client, path + '/creative-plans', {'type': 'main_image', 'title': '人工主图方案', 'content': {'headline': '早餐随身带', 'description': '突出独立包装'}, 'status': 'draft'})
    link = create(client, path + '/promotion-links', {'label': '推广入口', 'url': 'https://example.com/oat', 'scenario': '示例场景'})
    experiment = create(client, path + '/ad-experiments', {'name': '早餐人群实验', 'objective': '观察点击和转化', 'daily_budget': 50, 'promotion_link_id': link['id']})
    record = create(client, path + '/performance-records', {'ad_experiment_id': experiment['id'], 'promotion_link_id': link['id'], 'period_start': '2026-09-01', 'period_end': '2026-09-07', 'impressions': 1000, 'clicks': 100, 'conversions': 10, 'spend': 100, 'revenue': 300})
    assert Decimal(record['ctr']) == Decimal('0.1')
    assert Decimal(record['roi']) == Decimal('3')
    dashboard = client.get('/api/v1' + path + '/ad-experiments/dashboard').json()
    assert dashboard['measured_experiments'] == 1
    create(client, path + '/review-reports', {'period_start': '2026-09-01', 'period_end': '2026-09-07', 'summary': '人工复盘：继续观察', 'insights': ['已有点击和转化'], 'next_actions': ['下周比较不同标题']})
    detail = client.get('/api/v1' + path).json()
    for key in ['competitors', 'creative_plans', 'promotion_links', 'ad_experiments', 'performance_records', 'review_reports']:
        assert len(detail[key]) == 1, key


def test_diagnosis_generation_writes_record_with_source(client):
    """诊断生成落库并标注来源；未配置模型时降级为规则结果（FR-06/FR-07）。"""
    item = product(client)
    response = client.post(f"/api/v1/products/{item['id']}/diagnoses/generate")
    assert response.status_code == 201, response.text
    diagnosis = response.json()
    # 测试环境不配置模型密钥，必须走规则回退且不伪造模型来源。
    assert diagnosis['source'] == 'rules'
    assert diagnosis['positioning']

    detail = client.get(f"/api/v1/products/{item['id']}").json()
    assert len(detail['diagnoses']) == 1
    assert detail['generation_jobs'] == []


def test_document_csv_preview_then_commit(client):
    payload = {'csv_text': 'store_name,platform,name,price\n示例食品店,douyin,导入商品,19.90', 'commit': False}
    response = client.post('/api/v1/workspace/imports/products', json=payload)
    assert response.status_code == 200, response.text
    assert response.json()['error_count'] == 0
    assert client.get('/api/v1/products').json() == []
    response = client.post('/api/v1/workspace/imports/products', json={**payload, 'commit': True})
    assert response.status_code == 200, response.text
    assert response.json()['created_count'] == 1
    assert len(client.get('/api/v1/products').json()) == 1


def test_swagger_and_authentication_boundary(client):
    assert client.get('/docs').status_code == 200
    spec = client.get('/openapi.json').json()
    assert spec['components']['securitySchemes']['HTTPBearer']['scheme'] == 'bearer'
    assert spec['paths']['/api/v1/products']['post']['security'] == [{'HTTPBearer': []}]
    client.headers.pop('Authorization')
    assert client.get('/api/v1/products').status_code == 401


def test_demo_data_seeds_two_product_images_and_stays_idempotent(client):
    """演示数据要为两个商品都挂上已通过的图片素材，重复调用不能产生重复记录。"""
    first = client.post('/api/v1/workspace/demo-data')
    assert first.status_code == 201, first.text
    product_ids = first.json()['product_ids']
    assert len(product_ids) == 2

    # 图片文件由部署侧放入 uploads，接口只保证引用记录存在且互不重复。
    for product_id in product_ids:
        detail = client.get(f'/api/v1/products/{product_id}').json()
        asset_urls = [asset['url'] for asset in detail['generated_assets']]
        assert len(asset_urls) == 1
        assert asset_urls[0].startswith('/uploads/demo-')
        assert len(detail['generation_jobs']) == 1

    second = client.post('/api/v1/workspace/demo-data')
    assert second.status_code == 201, second.text
    assert second.json()['message'] == '演示数据已存在，已返回现有数据。'
    for product_id in product_ids:
        detail = client.get(f'/api/v1/products/{product_id}').json()
        assert len(detail['generated_assets']) == 1
