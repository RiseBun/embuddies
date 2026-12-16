from pathlib import Path
import json
import pytest
from agentic_cap.eua_v3 import agent
from agentic_cap.eua_v3.gateway import Gateway, GatewayError
from agentic_cap.eua_v3.scene import Scene


@pytest.fixture
def scene(tmp_path):
    s = Scene(tmp_path / "new")
    for key,x in (("can",-.13),("dish",.05)):
        assert s.edit("add_asset",dict(asset_type="plate" if key=="dish" else "alphabet_soup",
                                        object_id=key, local_x=x))["ok"]
    assert s.edit("define_task",dict(target_id="can",destination_id="dish",relation="on",language="Put can on dish"))["ok"]
    assert s.edit("place_relative",dict(object_id="can",anchor_id="dish",relation="left_of",distance_m=.18))["ok"]
    return s


def test_branch_persists_without_inheriting_approval(scene,tmp_path):
    scene.save()
    child = Scene(tmp_path/"child",scene.folder)
    assert not child.tb.acceptance()["ok"]
    assert child.edit("move_object",dict(object_id="dish",local_x=.04,local_y=.06))["ok"]
    assert child.graph()["objects"][0]["local_xy"] == [-.14,.06]
    assert scene.graph()["objects"][0]["local_xy"] == [-.13,0]
    assert child.edit("unlink",dict(object_id="can"))["ok"]
    assert child.edit("move_object",dict(object_id="dish",local_x=.1,local_y=.06))["ok"]
    assert child.graph()["objects"][0]["local_xy"] == [-.14,.06]


@pytest.mark.parametrize("name,args",[
    ("move_object",dict(object_id="dish",local_x=-.46,local_y=.01)),
    ("place_relative",dict(object_id="dish",anchor_id="can",relation="right_of",distance_m=.18)),
    ("place_relative",dict(object_id="can",anchor_id="dish",relation="left_of",distance_m=.02)),
    ("remove_object",dict(object_id="dish")),
    ("move_object",dict(object_id="can",local_x=.2,local_y=.01)),
    ("add_asset",dict(object_id="can",asset_type="plate")),
    ("save_skill_memory",{})])
def test_rollback(scene,name,args):
    before = json.dumps(scene.graph(),sort_keys=True)
    rev = scene.tb.revision
    assert not scene.edit(name,args)["ok"]
    assert json.dumps(scene.graph(),sort_keys=True)==before
    assert scene.tb.revision==rev


def test_between(scene):
    assert scene.edit("add_asset",dict(object_id="fruit",asset_type="butter",local_x=.39))["ok"]
    assert scene.edit("between",dict(object_id="dish",first="can",second="fruit"))["ok"] is False
    assert scene.edit("unlink",dict(object_id="can"))["ok"]
    assert scene.edit("between",dict(object_id="dish",first="can",second="fruit"))["ok"]
    assert scene.graph()["objects"][1]["local_xy"] == [.13,0]


@pytest.mark.parametrize("model,field",[("gpt-5.6-terra","max_completion_tokens"),
                                         ("qwen3-vl-plus","max_tokens")])
def test_wire(monkeypatch,model,field):
    monkeypatch.setenv("EUA_API_KEY","placeholder")
    monkeypatch.setenv("EUA_API_BASE","https://example.invalid/v1/")
    def post(url,**kw):
        assert url=="https://example.invalid/v1/chat/completions"
        assert {field}==set(kw["json"]) & {"max_tokens","max_completion_tokens"}
        assert "placeholder" not in str(kw["json"])
        return type("Reply",(),{"status_code":401})()
    monkeypatch.setattr("requests.post",post)
    with pytest.raises(GatewayError,match="HTTP 401"):
        Gateway(model).call([],[])


def test_failed_gateway_cannot_approve(tmp_path,monkeypatch):
    monkeypatch.setattr(agent,"ROOT",tmp_path)
    class NoGateway:
        model="fixture"
        calls=[]
        def call(self,*_):
            raise GatewayError("offline")
    result = agent.run("unit test",gateway=NoGateway())
    assert not result["approved"] and "demo" not in result
    assert result["gateway_error"]=="offline"


def test_finish_requires_review(tmp_path,monkeypatch):
    monkeypatch.setattr(agent,"ROOT",tmp_path)
    class Premature:
        model="fixture"
        calls=[]
        def call(self,messages,tools):
            assert "finish" not in {t["function"]["name"] for t in tools}
            return [{"function":{"name":"finish","arguments":"{}"}}]
    report=agent.run("empty",gateway=Premature(),max_turns=1)
    assert not report["approved"] and not report["events"][0]["result"]["ok"]
    assert not list(Path(tmp_path).rglob("*.h5"))
