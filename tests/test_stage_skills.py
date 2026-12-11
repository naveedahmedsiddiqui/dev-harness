"""stage.py must give each agent the full text of its skills, or stop."""
import json, os, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
import stage

def skill(name):
    return (ROOT / 'plugins/harness/skills' / name / 'SKILL.md').read_text(encoding='utf-8').strip()

class StageSkillTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)  # runs before tmp.cleanup, which Windows needs
        os.chdir(tmp.name)

    def agent(self, skills):
        Path('.claude/agents').mkdir(parents=True, exist_ok=True)
        Path('.claude/agents/designer.md').write_text(f'---\nname: designer\n{skills}---\nBody\n', encoding='utf-8')

    def project_skill(self, name, text):
        folder = Path('.claude/skills', name)
        folder.mkdir(parents=True)
        (folder / 'SKILL.md').write_text(text, encoding='utf-8')

    def test_plugin_agents_get_every_listed_skill(self):
        self.assertIn(skill('ethics'), stage.skills_text('ethics-reviewer'))
        text = stage.skills_text('principal-reviewer')
        for name in ('product-need', 'architecture', 'data-performance', 'delivery-operations'):
            self.assertIn(skill(name), text)

    def test_project_agent_mixes_project_and_plugin_skills(self):
        self.project_skill('brand', 'PROJECT BRAND RULES')
        self.agent('skills: [brand, harness:ethics]\n')
        text = stage.skills_text('designer')
        self.assertIn('PROJECT BRAND RULES', text)
        self.assertIn(skill('ethics'), text)

    def test_missing_or_unsafe_skill_stops(self):
        for value in ('[brand]', '[ethics]', '[harness:nope]', '[../x]', ''):
            with self.subTest(value=value):
                self.agent(f'skills: {value}\n')
                with self.assertRaises(SystemExit):
                    stage.skills_text('designer')

    def test_no_skills_list_is_allowed_but_no_agent_is_not(self):
        self.agent('')
        self.assertEqual(stage.skills_text('designer'), '')
        with self.assertRaises(SystemExit):
            stage.skills_text('nobody')

    def test_skill_text_reaches_the_command(self):
        seen = {}
        def run(cmd, **_):
            seen['agent'] = cmd[cmd.index('--agent') + 1]
            seen['text'] = Path(cmd[cmd.index('--append-system-prompt-file') + 1]).read_text(encoding='utf-8')
            return types.SimpleNamespace(stdout=json.dumps({'subtype': 'success', 'result': 'ok'}))
        with mock.patch.object(stage.subprocess, 'run', run):
            stage.ask('ethics-reviewer', 'x')
        self.assertEqual(seen['agent'], 'harness:ethics-reviewer')
        self.assertIn(skill('ethics'), seen['text'])
