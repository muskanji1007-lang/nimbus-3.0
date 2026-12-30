from django.test import SimpleTestCase


class RootHealthCheckTests(SimpleTestCase):
    def test_root_get_returns_ok_json_without_db_queries(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(
            response.json(),
            {
                "status": "ok",
                "service": "NIMBUS 3.0 Backend",
                "message": "Backend is running successfully.",
            },
        )

    def test_root_post_is_method_not_allowed(self):
        response = self.client.post("/")

        self.assertEqual(response.status_code, 405)
