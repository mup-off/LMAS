from rest_framework import serializers

from .models import User


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, min_length=8)

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name", "email", "phone",
            "role", "supplier", "supplier_name", "is_active", "password", "date_joined", "last_login",
        ]
        read_only_fields = ["date_joined", "last_login"]

    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)

    def validate(self, attrs):
        role = attrs.get("role", self.instance.role if self.instance else User.Role.STOREKEEPER)
        supplier = attrs.get("supplier", self.instance.supplier if self.instance else None)
        if role == User.Role.SUPPLIER and supplier is None:
            raise serializers.ValidationError({"supplier": "Choose the supplier company this account belongs to."})
        if role != User.Role.SUPPLIER:
            attrs["supplier"] = None  # only supplier accounts are linked to a supplier
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        user = User(**validated_data)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "email", "phone", "role", "supplier", "supplier_name"]
        read_only_fields = ["id", "username", "role", "supplier"]

    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)
