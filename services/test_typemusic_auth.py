import base64, hashlib, hmac, json, unittest
from unittest.mock import Mock
from typemusic_auth import issue_music_token, handle_music_token

class TokenTests(unittest.TestCase):
    def test_signed_scope_and_no_account_secrets(self):
        result = issue_music_token(42, 'https://typewords.example', 's' * 64, now=1000)
        header, payload, signature = result['token'].split('.')
        decode = lambda part: base64.urlsafe_b64decode(part + '=' * (-len(part) % 4))
        claims = json.loads(decode(payload))
        self.assertEqual(claims, {'iss':'https://typewords.example','sub':'42','aud':'typemusic','scope':'music','iat':1000,'exp':1300})
        self.assertEqual(decode(signature), hmac.new(b's'*64, (header+'.'+payload).encode(), hashlib.sha256).digest())
        self.assertNotIn('email', claims)
    def test_requires_verified_existing_session(self):
        handler = Mock()
        handler.user.side_effect = PermissionError('revoked')
        with self.assertRaises(PermissionError): handle_music_token(handler, 'https://typewords.example', 's'*64)
        handler.reply.assert_not_called()
    def test_uses_server_identity_not_request_body(self):
        handler = Mock()
        handler.user.return_value = {'id':42}
        handler.body.return_value = {'id':999}
        handle_music_token(handler, 'https://typewords.example', 's'*64)
        claims=json.loads(base64.urlsafe_b64decode(handler.reply.call_args[0][1]['token'].split('.')[1]+'=='))
        self.assertEqual(claims['sub'],'42')
        handler.rate.assert_called_once_with('typemusic-token',30,60)
    def test_missing_secret_fails_closed(self):
        handler=Mock();handler.user.return_value={'id':42}
        handle_music_token(handler,'https://typewords.example','')
        self.assertEqual(handler.reply.call_args[0][0],503)
    def test_invalid_user_and_secret_rejected(self):
        for user in [0,-1,True,'42']:
            with self.assertRaises(ValueError):issue_music_token(user,'https://typewords.example','s'*64)
        with self.assertRaises(ValueError):issue_music_token(1,'https://typewords.example','short')

if __name__ == '__main__':unittest.main()
