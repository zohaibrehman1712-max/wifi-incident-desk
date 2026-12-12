import io
import json
import unittest
from unittest.mock import patch
import agent

class AgentTest(unittest.TestCase):
    def test_evidence_tool_roundtrip(self):
        calls=[]
        def completion(req,timeout):
            payload=json.loads(req.data)
            if len(calls)==0:
                message={"role":"assistant","content":None,"tool_calls":[{"id":"test1","type":"function","function":{"name":"read_device_health","arguments":"{}"}}]}
            else:
                self.assertEqual(json.loads(payload["messages"][-1]["content"])[0]["status"],"offline")
                message={"content":json.dumps({"symptom":"unknown","summary":"No service","next_check":"Verify switch power."})}
            calls.append(payload)
            return io.BytesIO(json.dumps({"choices":[{"message":message}]}).encode())
        with patch.dict("os.environ",{"OPENAI_API_KEY":"test"}),patch.object(agent,"urlopen",completion):
            result=agent.investigate("Offline",lambda name:[{"status":"offline"}])
        self.assertEqual(result[3],["read_device_health"])
        self.assertEqual(len(calls),2)
