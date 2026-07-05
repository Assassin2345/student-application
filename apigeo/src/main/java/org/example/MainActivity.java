package org.example;
import android.Manifest;
import android.content.pm.PackageManager;
import android.location.Location;
import android.os.Bundle;
import android.os.Looper;
import android.view.View;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;
import androidx.annotation.NonNull;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import com.google.android.gms.location.FusedLocationProviderClient;
import com.google.android.gms.location.LocationCallback;
import com.google.android.gms.location.LocationRequest;
import com.google.android.gms.location.LocationResult;
import com.google.android.gms.location.LocationServices;
import com.google.android.gms.location.Priority;
import com.google.android.gms.tasks.OnFailureListener;
import com.google.android.gms.tasks.OnSuccessListener;
public class MainActivity {
    private static final int LOCATION_PERMISSION_CODE = 100;
    private FusedLocationProviderClient fusedLocationClient;
    private LocationCallback locationCallback;
    private TextView tvLocation;
    private Button btnGetLocation;
    private Button btnStartTracking;
    private Button btnStopTracking;
    private boolean isTracking = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        // Инициализация views
        tvLocation = findViewById(R.id.tvLocation);
        btnGetLocation = findViewById(R.id.btnGetLocation);
        btnStartTracking = findViewById(R.id.btnStartTracking);
        btnStopTracking = findViewById(R.id.btnStopTracking);
        // Инициализация FusedLocationProviderClient
        fusedLocationClient = LocationServices.getFusedLocationProviderClient(this);
        // Callback для получения обновлений локации
        locationCallback = new LocationCallback() {
            @Override
            public void onLocationResult(@NonNull LocationResult locationResult) {
                if (locationResult == null) {
                    return;
                }
                for (Location location : locationResult.getLocations()) {
                    if (location != null) {
                        updateLocationUI(location);
                    }
                }
            }
        };
        // Обработчики кнопок
        btnGetLocation.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                getCurrentLocation();
            }
        });
        btnStartTracking.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                startLocationUpdates();
            }
        });
        btnStopTracking.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                stopLocationUpdates();
            }
        });
    }

    // Получить текущую локацию (один раз)
    private void getCurrentLocation() {
        if (!checkPermissions()) {
            requestPermissions();
            return;
        }
        fusedLocationClient.getLastLocation()
                .addOnSuccessListener(this, new OnSuccessListener<Location>() {
                    @Override
                    public void onSuccess(Location location) {
                        if (location != null) {
                            updateLocationUI(location);
                        } else {
                            tvLocation.setText("Не удалось получить локацию.\nПопробуйте включить GPS.");
                            Toast.makeText(MainActivity.this,
                                    "Локация недоступна", Toast.LENGTH_SHORT).show();
                        }
                    }
                })
                .addOnFailureListener(this, new OnFailureListener() {
                    @Override
                    public void onFailure(@NonNull Exception e) {
                        tvLocation.setText("Ошибка: " + e.getMessage());
                        Toast.makeText(MainActivity.this,
                                "Ошибка получения локации", Toast.LENGTH_SHORT).show();
                    }
                });
    }

    // Начать непрерывное отслеживание локации
    private void startLocationUpdates() {
        if (!checkPermissions()) {
            requestPermissions();
            return;
        }

        LocationRequest locationRequest = new LocationRequest.Builder(
                Priority.PRIORITY_HIGH_ACCURACY, 5000) // Обновление каждые 5 секунд
                .setMinUpdateIntervalMillis(2000) // Минимальный интервал 2 секунды
                .setMaxUpdateDelayMillis(10000) // Максимальная задержка 10 секунд
                .build();

        fusedLocationClient.requestLocationUpdates(
                locationRequest,
                locationCallback,
                Looper.getMainLooper()
        ).addOnSuccessListener(this, new OnSuccessListener<Void>() {
            @Override
            public void onSuccess(Void aVoid) {
                isTracking = true;
                tvLocation.setText("Отслеживание запущено...\nОжидание данных GPS");
                Toast.makeText(MainActivity.this, "Отслеживание запущено", Toast.LENGTH_SHORT).show();
                btnStartTracking.setEnabled(false);
                btnStopTracking.setEnabled(true);
            }
        }).addOnFailureListener(this, new OnFailureListener() {
            @Override
            public void onFailure(@NonNull Exception e) {
                isTracking = false;
                tvLocation.setText("Ошибка запуска отслеживания: " + e.getMessage());
                Toast.makeText(MainActivity.this, "Ошибка запуска отслеживания", Toast.LENGTH_SHORT).show();
                btnStartTracking.setEnabled(true);
                btnStopTracking.setEnabled(false);
            }
        });
    }

    // Остановить отслеживание
    private void stopLocationUpdates() {
        if (isTracking) {
            fusedLocationClient.removeLocationUpdates(locationCallback);
            isTracking = false;
            Toast.makeText(this, "Отслеживание остановлено", Toast.LENGTH_SHORT).show();

            btnStartTracking.setEnabled(true);
            btnStopTracking.setEnabled(false);
        }
    }

    // Обновить UI с данными локации
    private void updateLocationUI(Location location) {
        String locationText = String.format(
                "Широта: %.6f\n" +
                        "Долгота: %.6f\n" +
                        "Точность: %.2f м\n" +
                        "Высота: %.2f м\n" +
                        "Скорость: %.2f м/с\n" +
                        "Время: %s",
                location.getLatitude(),
                location.getLongitude(),
                location.getAccuracy(),
                location.getAltitude(),
                location.getSpeed(),
                new java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.getDefault())
                        .format(new java.util.Date(location.getTime()))
        );
        tvLocation.setText(locationText);
    }

    // Проверка наличия разрешений
    private boolean checkPermissions() {
        int fineLocation = ContextCompat.checkSelfPermission(this,
                Manifest.permission.ACCESS_FINE_LOCATION);
        int coarseLocation = ContextCompat.checkSelfPermission(this,
                Manifest.permission.ACCESS_COARSE_LOCATION);

        return fineLocation == PackageManager.PERMISSION_GRANTED &&
                coarseLocation == PackageManager.PERMISSION_GRANTED;
    }

    // Запрос разрешений у пользователя
    private void requestPermissions() {
        ActivityCompat.requestPermissions(
                this,
                new String[]{
                        Manifest.permission.ACCESS_FINE_LOCATION,
                        Manifest.permission.ACCESS_COARSE_LOCATION
                },
                LOCATION_PERMISSION_CODE
        );
    }

    // Обработка результата запроса разрешений
    @Override
    public void onRequestPermissionsResult(int requestCode,
                                           @NonNull String[] permissions,
                                           @NonNull int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);

        if (requestCode == LOCATION_PERMISSION_CODE) {
            if (grantResults.length > 0 &&
                    grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                Toast.makeText(this, "Разрешение получено", Toast.LENGTH_SHORT).show();
                getCurrentLocation();
            } else {
                Toast.makeText(this,
                        "Разрешение отклонено. Геолокация не будет работать.",
                        Toast.LENGTH_LONG).show();
            }
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        // Останавливаем отслеживание при сворачивании приложения
        if (isTracking) {
            stopLocationUpdates();
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        // Очистка ресурсов
        if (isTracking) {
            fusedLocationClient.removeLocationUpdates(locationCallback);
        }
    }
}