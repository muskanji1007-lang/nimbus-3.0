from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthCheckView(APIView):
    """Lightweight root health-check endpoint with no DB or external calls."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def get(self, request):
        return Response(
            {
                "status": "ok",
                "service": "NIMBUS 3.0 Backend",
                "message": "Backend is running successfully.",
            },
            status=status.HTTP_200_OK,
        )
