#include <Arduino.h>

// ==========================================
// CONFIGURACAO DOS PINOS
// ==========================================

#define ECG_OUTPUT 36  // VP - GPIO36 - ADC1
#define ECG_LO_MINUS 4 // D4 - GPIO4
#define ECG_LO_PLUS 2  // D2 - GPIO2

// ==========================================
// CONFIGURACAO
// ==========================================

#define SAMPLE_INTERVAL 100 // Intervalo entre leituras (ms)

unsigned long lastSample = 0;

// ==========================================
// INICIALIZACAO
// ==========================================

void setup()
{
    Serial.begin(115200);

    delay(1000);

    pinMode(ECG_LO_MINUS, INPUT);
    pinMode(ECG_LO_PLUS, INPUT);

    analogReadResolution(12);

    analogSetPinAttenuation(ECG_OUTPUT, ADC_11db);

    Serial.println();
    Serial.println("================================");
    Serial.println("       TESTE AD8232 + ESP32");
    Serial.println("================================");

    Serial.println("ESP32 inicializado!");
    Serial.println("GPIO36 configurado como ADC.");
    Serial.println("GPIO4 configurado como LO-.");
    Serial.println("GPIO2 configurado como LO+.");

    Serial.println();
    Serial.println("Iniciando leituras...");
    Serial.println();
}

// ==========================================
// LEITURA DO SENSOR
// ==========================================

void loop()
{
    unsigned long currentTime = millis();

    if (currentTime - lastSample >= SAMPLE_INTERVAL)
    {
        lastSample = currentTime;

        // Leitura analogica
        int rawValue = analogRead(ECG_OUTPUT);

        // Conversao para milivolts
        uint32_t voltage = analogReadMilliVolts(ECG_OUTPUT);

        // Leitura dos pinos de deteccao
        int loMinus = digitalRead(ECG_LO_MINUS);
        int loPlus = digitalRead(ECG_LO_PLUS);

        // ==================================
        // EXIBICAO DOS RESULTADOS
        // ==================================

        Serial.println("--------------------------------");

        Serial.print("OUTPUT RAW: ");
        Serial.println(rawValue);

        Serial.print("OUTPUT VOLTAGE: ");
        Serial.print(voltage);
        Serial.println(" mV");

        Serial.print("LO-: ");
        Serial.println(loMinus);

        Serial.print("LO+: ");
        Serial.println(loPlus);

        // ==================================
        // DIAGNOSTICO
        // ==================================

        Serial.print("DIAGNOSTICO: ");

        if (rawValue == 0)
        {
            Serial.println("ATENCAO - Sinal zerado!");
        }
        else if (rawValue >= 4095)
        {
            Serial.println("ATENCAO - ADC saturado!");
        }
        else
        {
            Serial.println("Leitura analogica recebida.");
        }

        Serial.println();
    }
}